"""证据包导出（wire-provenance-ledger 任务 7.1）。

证据包 = 客户自持的完整账本快照，布局与离线核验脚本
``fd-wire/scripts/evidence_verify.py``（格式权威）逐字对齐::

    ledger.jsonl                # 该账本全部事件（每行一个 JSON 对象 =
                                #   完整信封 dict + event_hash + created_at）
    checkpoints/epoch-<N>.json  # 客户自持检查点（anchor-customer 模式，
                                #   拷前校验 merkle_root/epoch 与回执一致）
    anchors/epoch-<N>.ots       # OTS 凭据（base64 回执物化），README 如实
                                #   列出已物化/缺失
    manifest.json               # 包内全部文件 SHA256 清单

完整性链条：检查点拷入前必须与对应 ``ledger.epoch.sealed`` 回执的
``merkle_root``/``epoch`` 一致，不一致或找不到回执即构建失败——绝不把
未验证的检查点当"已交付证据"发给客户。

明文负载说明（设计允许）：``ledger.jsonl`` 每行携带完整 ``payload``。
"链上零明文"红线约束的是**锚定后端提交到外部的**内容（仅哈希与最小
元数据）；证据包是客户自己的数据交付客户自己，包内明文不越出客户
信任边界。离线核验脚本亦按"信封含 payload"的口径重算
payload_hash/event_hash（见其 ``_ENVELOPE_HASH_FIELDS`` 与哈希口径注释）。

只读账本：本模块仅 SELECT 与文件写，绝不 append/UPDATE/DELETE。
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import envelope
from .models import LedgerEvent
from .sealing import RECEIPT_TYPE
from .settings import get_settings

#: 检查点文件名 → epoch（``epoch-<N>.json``）
_EPOCH_FILE = re.compile(r"epoch-(\d+)\.json")


def checkpoint_dir_setting() -> str:
    """防御式读取 ``checkpoint_dir``（并行封存器任务可能尚未落该字段）。

    缺字段/空串 = 未配置客户自持检查点目录，证据包的 checkpoints/ 留空。
    """
    return str(getattr(get_settings(), "checkpoint_dir", "") or "")


def _envelope_line(row: LedgerEvent) -> str:
    """账本行 → ledger.jsonl 单行 JSON（信封全字段 + event_hash + created_at）。

    核验脚本按 ``envelope.envelope_from_row`` 同构字段重算比对：列名即行
    属性名（id/ledger/seq/…），``v`` 代入当前表世代，``created_at`` 不参与
    event_hash（离线侧哈希基排除该字段，两侧口径一致）。
    """
    env = envelope.envelope_from_row(row)
    env["event_hash"] = row.event_hash
    env["created_at"] = row.created_at.isoformat() if row.created_at else None
    return json.dumps(env, ensure_ascii=False, separators=(",", ":"))


def checkpoint_path(ledger: str, epoch: int) -> Path | None:
    """客户自持检查点文件路径（未配置 checkpoint_dir 或文件不存在 → None）。

    目录约定：``<checkpoint_dir>/<ledger>/epoch-<N>.json``（与封存器任务
    的落盘布局一致；导出与单文件下载共用本入口）。
    """
    root = checkpoint_dir_setting()
    if not root:
        return None
    return Path(root) / ledger / f"epoch-{epoch}.json"


def _receipts_by_epoch(db: Session, ledger: str) -> dict[int, dict]:
    """该账本全部 ``ledger.epoch.sealed`` 回执 payload 按 epoch 索引。"""
    rows = (
        db.execute(
            select(LedgerEvent).where(
                LedgerEvent.ledger == ledger, LedgerEvent.type == RECEIPT_TYPE
            )
        )
        .scalars()
        .all()
    )
    out: dict[int, dict] = {}
    for row in rows:
        payload = row.payload or {}
        epoch = payload.get("epoch")
        if isinstance(epoch, int):
            out[epoch] = payload
    return out


def _copy_checkpoint_verified(
    cp_file: Path, receipts: dict[int, dict], dest_dir: Path
) -> None:
    """校验检查点 ``merkle_root``/``epoch`` 与对应回执一致后拷入包内。

    不一致/无对应回执 ⇒ 抛 ``ValueError``（构建失败）：证据包要么完整可
    核验，要么不产出——绝不把未验证的检查点当"已交付证据"发出去。
    """
    epoch = int(_EPOCH_FILE.fullmatch(cp_file.name).group(1))
    receipt = receipts.get(epoch)
    if receipt is None:
        raise ValueError(
            f"检查点 {cp_file.name} 无对应 ledger.epoch.sealed 回执（epoch={epoch}）"
        )
    try:
        cp = json.loads(cp_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"检查点 {cp_file.name} 不可读/非 JSON：{exc}") from exc
    if not isinstance(cp, dict):
        raise ValueError(f"检查点 {cp_file.name} 结构非法（非 JSON 对象）")
    if cp.get("merkle_root") != receipt.get("merkle_root"):
        raise ValueError(
            f"检查点 {cp_file.name} merkle_root 与回执不符"
            f"（检查点 {str(cp.get('merkle_root'))[:16]}…，"
            f"回执 {str(receipt.get('merkle_root'))[:16]}…）"
        )
    if cp.get("epoch") != epoch:
        raise ValueError(
            f"检查点 {cp_file.name} epoch 与文件名不符（{cp.get('epoch')!r}）"
        )
    shutil.copy2(cp_file, dest_dir / cp_file.name)


def _write_anchors(
    anchors_dir: Path, receipts: dict[int, dict]
) -> None:
    """物化 OTS 凭据并写如实 README（无凭据/解码失败如实标注缺失）。

    - ``backend == ots`` 且有 ``external_ref``：base64 解码写入
      ``anchors/epoch-<N>.ots``（客户端可交给 ``ots verify``）；
    - 凭据缺失/无法解码：README 标注缺失，不伪造空文件；
    - ``backend == customer``：检查点已在 ``checkpoints/``（ed25519 自持签名）。
    """
    lines = [
        "外部锚定凭据（OpenTimestamps .ots 等）落本目录。",
        "离线核验脚本（evidence_verify.py）不联网复核，仅列出供人工/工具复核。",
    ]
    any_anchor = False
    for epoch in sorted(receipts):
        payload = receipts[epoch]
        backend = payload.get("backend")
        if backend == "ots":
            ref = payload.get("external_ref")
            name = f"epoch-{epoch}.ots"
            if not ref:
                lines.append(f"epoch-{epoch}: OTS 凭据缺失（回执无 external_ref）")
                continue
            try:
                blob = base64.b64decode(ref, validate=True)
            except Exception:  # noqa: BLE001 —— 非法 base64 如实标注
                lines.append(
                    f"epoch-{epoch}: OTS 凭据缺失（external_ref 非合法 base64）"
                )
                continue
            (anchors_dir / name).write_bytes(blob)
            lines.append(f"{name}（backend=ots, {len(blob)} 字节）")
            any_anchor = True
        elif backend == "customer":
            lines.append(
                f"epoch-{epoch}: backend=customer，检查点见 checkpoints/epoch-{epoch}.json"
            )
    if not any_anchor and not any(
        p.get("backend") == "customer" for p in receipts.values()
    ):
        lines.append("（未封存任何 epoch 或后端无外部凭据：本目录如实为空）")
    (anchors_dir / "README.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def _write_manifest(out_dir: Path) -> None:
    """``manifest.json``：包内全部文件（除自身）的 SHA256，供一键完整性校验。"""
    files = {
        path.relative_to(out_dir).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(out_dir.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(
            {"algorithm": "sha256", "files": files},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def build_evidence_bundle(db: Session, ledger: str, out_dir: Path) -> Path:
    """在 ``out_dir`` 组装该账本的完整证据包（只读账本；返回 ``out_dir``）。

    - ``ledger.jsonl``：该账本全部事件按 seq 升序逐行写出；
    - ``checkpoints/``：``checkpoint_dir/<ledger>/epoch-*.json`` 拷入，**拷前
      校验**每个检查点的 ``merkle_root``/``epoch`` 与对应 ``ledger.epoch.sealed``
      回执一致；不一致/无回执 ⇒ 构建失败（绝不交付未验证检查点）；
    - ``anchors/``：OTS 凭据（base64）解码物化为 ``epoch-N.ots``，README 如实
      列出已物化/缺失；
    - ``manifest.json``：全部文件 SHA256 清单。
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = (
        db.execute(
            select(LedgerEvent)
            .where(LedgerEvent.ledger == ledger)
            .order_by(LedgerEvent.seq)
        )
        .scalars()
        .all()
    )
    with (out_dir / "ledger.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(_envelope_line(row) + "\n")

    receipts = _receipts_by_epoch(db, ledger)

    checkpoints_dir = out_dir / "checkpoints"
    checkpoints_dir.mkdir(exist_ok=True)
    cp_root = checkpoint_dir_setting()
    if cp_root:
        source_dir = Path(cp_root) / ledger
        if source_dir.is_dir():
            for cp_file in sorted(source_dir.glob("epoch-*.json")):
                _copy_checkpoint_verified(cp_file, receipts, checkpoints_dir)

    anchors_dir = out_dir / "anchors"
    anchors_dir.mkdir(exist_ok=True)
    _write_anchors(anchors_dir, receipts)

    _write_manifest(out_dir)
    return out_dir
