"""provenance 端点测试（wire-provenance-ledger 任务 2.x）。

覆盖：ingest 令牌校验（无/错令牌 401、对令牌 200）、ingest 入账与
event_id 幂等、时间线（倒序/before_seq/主体过滤/鉴权 401/跨企业 404）、
status（档位/完整性/无事件如实标注）、tier 调档（含非法档 422）、
overview 概览。

鉴权走 datasets 路由同款身份（Bearer ID token → logto_sub → Customer，
wire-self-serve-launch 4.5）；数据集行经同库会话直插（本组端点不经引擎
通道）。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from fd_wire_api.app import app as fastapi_app
from fd_wire_api.datasets.db import get_session, reset_datasets_runtime
from fd_wire_api.datasets.models import Dataset
from fd_wire_api.provenance import reset_provenance_runtime
from fd_wire_api.provenance import ledger as provenance_ledger
from fd_wire_api.provenance.models import LedgerEvent
from fd_wire_api.provenance.settings import get_settings

from console_fixture import bearer, install_fake_jwks, make_console_env, mint_id_token

SUB_A = "sub-cust-001"
SUB_B = "sub-cust-002"
CUSTOMER_A = bearer(mint_id_token(SUB_A))
CUSTOMER_B = bearer(mint_id_token(SUB_B))

#: 令牌→账本绑定（每个令牌只能写其绑定账本；api 侧 fail-closed 依赖此配置）。
TOKEN_A = "tok-a"
TOKEN_B = "tok-b"
TOKENS_ENV = json.dumps({TOKEN_A: "cust-001", TOKEN_B: "cust-002"})


@pytest.fixture()
def provenance_env(tmp_path, monkeypatch):
    """隔离运行时（内存库）+ 全量 app TestClient（与 datasets 测试同款）。"""
    monkeypatch.setenv("FD_WIRE_DATASETS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("FD_WIRE_DATASETS_AUTO_CREATE_TABLES", "1")
    monkeypatch.setenv("FD_WIRE_DATASETS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("FD_WIRE_PROVENANCE_INGEST_TOKENS", TOKENS_ENV)
    install_fake_jwks(monkeypatch)
    make_console_env(
        tmp_path, monkeypatch,
        customers=[(SUB_A, "cust-001"), (SUB_B, "cust-002")],
    )
    reset_datasets_runtime()
    reset_provenance_runtime()
    with TestClient(fastapi_app) as client:
        yield SimpleNamespace(client=client, tmp_path=tmp_path, monkeypatch=monkeypatch)
    reset_provenance_runtime()
    reset_datasets_runtime()


def make_dataset(customer: str = "cust-001", key: str = "sales_2026") -> None:
    """直插数据集登记行（本组端点只读 datasets 元数据，不经引擎通道）。"""
    db = get_session()
    db.add(Dataset(customer_id=customer, key=key, name=key, source_kind="upload"))
    db.commit()
    db.close()


def ingest(
    client: TestClient,
    *,
    ledger: str = "cust-001",
    type: str = "dataset.correction.added",
    key: str = "sales_2026",
    event_id: str | None = None,
    headers: dict | None = None,
    token: str | None = "auto",
):
    body = {
        "ledger": ledger,
        "type": type,
        "actor": {"kind": "customer", "id": ledger, "sig": None},
        "subject": {"kind": "dataset", "key": key},
        "payload": {"op": "update", "anchor": "pk:1", "correction_id": 7},
    }
    if event_id:
        body["event_id"] = event_id
    hdrs = dict(headers or {})
    if token is not None:
        if token == "auto":
            token = TOKEN_B if ledger == "cust-002" else TOKEN_A
        hdrs.setdefault("X-Provenance-Token", token)
    return client.post("/api/v1/provenance/ingest", json=body, headers=hdrs)


# ------------------------------------------------------------- ingest


def test_ingest_appends_and_returns_envelope(provenance_env) -> None:
    client = provenance_env.client
    first = ingest(client)
    assert first.status_code == 200, first.text
    env1 = first.json()
    assert env1["v"] == 1
    assert env1["seq"] == 1
    assert env1["algo"] == "sha256"
    assert env1["prev_hash"] == "sha256:" + "0" * 64
    assert env1["payload_hash"].startswith("sha256:")
    assert env1["event_hash"].startswith("sha256:")

    second = ingest(client)
    env2 = second.json()
    assert env2["seq"] == 2
    assert env2["prev_hash"] == env1["event_hash"]

    overview = client.get("/api/v1/provenance/overview", headers=CUSTOMER_A)
    assert overview.json()["last_seq"] == 2


def test_ingest_idempotent_same_event_id(provenance_env) -> None:
    client = provenance_env.client
    first = ingest(client, event_id="evt_http_dup")
    assert first.status_code == 200
    again = ingest(client, event_id="evt_http_dup")
    assert again.status_code == 200
    assert again.json()["seq"] == first.json()["seq"] == 1
    assert again.json()["id"] == first.json()["id"] == "evt_http_dup"

    following = ingest(client)
    assert following.json()["seq"] == 2  # 幂等重放未占号
    overview = client.get("/api/v1/provenance/overview", headers=CUSTOMER_A)
    assert overview.json()["last_seq"] == 2


def add_receipt(
    *, last_seq: int, epoch: int = 1, backend: str = "customer", ledger_name: str = "cust-001"
) -> int:
    """直插一条封存回执事件（subject=ledger，覆盖到 last_seq），返回回执 seq。"""
    db = get_session()
    row = provenance_ledger.append_event(
        db,
        ledger=ledger_name,
        type="ledger.epoch.sealed",
        actor={"kind": "platform", "id": "sealer"},
        subject={"kind": "ledger", "id": ledger_name},
        payload={
            "epoch": epoch,
            "first_seq": 1,
            "last_seq": last_seq,
            "merkle_root": "sha256:" + "0" * 64,
            "backend": backend,
        },
    )
    db.commit()
    seq = row.seq
    db.close()
    return seq


def test_ingest_fails_closed_without_token_config(provenance_env, monkeypatch) -> None:
    """令牌表未配置（或非法）：拒绝写入而非匿名放行（旧实现 200 ⇒ 红）。"""
    monkeypatch.setattr(get_settings(), "ingest_tokens", "")
    resp = ingest(provenance_env.client, token=TOKEN_A)
    assert resp.status_code == 503, resp.text
    assert "未配置令牌" in resp.json()["detail"]
    # 未配置时即便不带令牌也拒绝（不放行）
    assert ingest(provenance_env.client, token=None).status_code == 503


def test_ingest_token_enforced(provenance_env) -> None:
    """缺头/错头 401，对头 200（常量时间比对路径）。"""
    client = provenance_env.client
    assert ingest(client, token=None).status_code == 401
    assert ingest(client, token="wrong").status_code == 401
    ok = ingest(client, token=TOKEN_A)
    assert ok.status_code == 200, ok.text
    assert ok.json()["seq"] == 1


def test_ingest_token_bound_to_ledger(provenance_env) -> None:
    """令牌只可写其绑定账本：跨客户写入拒绝，本客户放行。"""
    client = provenance_env.client
    cross = ingest(client, ledger="cust-002", token=TOKEN_A)
    assert cross.status_code == 403, cross.text
    own = ingest(client, ledger="cust-001", token=TOKEN_A)
    assert own.status_code == 200, own.text
    other = ingest(client, ledger="cust-002", token=TOKEN_B)
    assert other.status_code == 200, other.text


def test_ingest_rejects_bad_body(provenance_env) -> None:
    resp = provenance_env.client.post(
        "/api/v1/provenance/ingest",
        json={"ledger": "", "type": "x", "actor": {}, "subject": {}, "payload": {}},
        headers={"X-Provenance-Token": TOKEN_A},
    )
    assert resp.status_code == 422


# ------------------------------------------------------------- 时间线 / 状态


def test_timeline_desc_filter_and_paging(provenance_env) -> None:
    client = provenance_env.client
    make_dataset(key="sales_2026")
    make_dataset(key="other_table")
    for _ in range(3):
        ingest(client, key="sales_2026")
    ingest(client, key="other_table")  # 他人不进本数据集时间线
    ingest(client, ledger="cust-002", key="sales_2026")  # 他人账本

    resp = client.get(
        "/api/v1/provenance/datasets/sales_2026/events", headers=CUSTOMER_A
    )
    assert resp.status_code == 200, resp.text
    events = resp.json()
    assert [e["seq"] for e in events] == [3, 2, 1]  # 倒序 + 主体过滤
    first = events[0]
    assert first["type"] == "dataset.correction.added"
    assert first["ts_platform"].endswith("Z")
    assert first["actor"] == {"kind": "customer", "id": "cust-001", "sig": None}
    assert first["subject"] == {"kind": "dataset", "key": "sales_2026"}
    assert first["payload"]["op"] == "update"
    assert first["event_id"].startswith("evt_")

    # before_seq 向上翻页
    older = client.get(
        "/api/v1/provenance/datasets/sales_2026/events",
        params={"before_seq": 3},
        headers=CUSTOMER_A,
    )
    assert [e["seq"] for e in older.json()] == [2, 1]
    limited = client.get(
        "/api/v1/provenance/datasets/sales_2026/events",
        params={"limit": 2},
        headers=CUSTOMER_A,
    )
    assert [e["seq"] for e in limited.json()] == [3, 2]


def test_timeline_auth_and_cross_customer_404(provenance_env) -> None:
    client = provenance_env.client
    make_dataset(key="sales_2026")

    no_header = client.get("/api/v1/provenance/datasets/sales_2026/events")
    assert no_header.status_code == 401

    stranger = client.get(
        "/api/v1/provenance/datasets/sales_2026/events", headers=CUSTOMER_B
    )
    assert stranger.status_code == 404

    missing = client.get(
        "/api/v1/provenance/datasets/no_such/events", headers=CUSTOMER_A
    )
    assert missing.status_code == 404


def test_status_without_events_notes_origin(provenance_env) -> None:
    """无事件数据集：如实标注启用前无历史、完整性 checked=0、不伪造起点。"""
    make_dataset(key="sales_2026")
    resp = provenance_env.client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["tier"] == "chain_only"  # 新数据集默认档（D6）
    assert body["integrity"] == {"ok": True, "checked": 0}
    assert body["anchored_through"] is None
    assert body["first_event_ts"] is None
    assert body["note"] == "启用前无历史事件（溯源起点=启用时点）"


def test_status_with_events(provenance_env) -> None:
    client = provenance_env.client
    make_dataset(key="sales_2026")
    first = ingest(client).json()

    resp = client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    body = resp.json()
    assert body["tier"] == "chain_only"
    assert body["integrity"] == {"ok": True, "checked": 1}
    assert body["first_event_ts"] == first["ts_platform"]
    assert body["note"] is None


def test_status_anchor_coverage_excludes_post_receipt_events(provenance_env) -> None:
    """回执只覆盖到 last_seq：其后新增事件如实计为未锚定（旧实现报全锚定 ⇒ 红）。"""
    client = provenance_env.client
    make_dataset(key="sales_2026")
    ingest(client)  # seq 1
    ingest(client)  # seq 2
    add_receipt(last_seq=2)  # seq 3（回执，覆盖到 2）
    ingest(client)  # seq 4（回执之后）
    ingest(client)  # seq 5（回执之后）

    resp = client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    body = resp.json()
    assert body["integrity"]["ok"] is True
    assert body["anchored_through"] == {
        "epoch": 1,
        "backend": "customer",
        "last_seq": 2,
        "unanchored_events": 2,
    }


def test_status_detects_broken_chain(provenance_env) -> None:
    """账本中段缺行（seq 跳号）：integrity.ok=false（旧实现只逐条验 hash ⇒ 误报 true）。"""
    from fd_wire_api.provenance import envelope

    client = provenance_env.client
    make_dataset(key="sales_2026")
    ingest(client)  # seq 1
    ingest(client)  # seq 2
    ingest(client)  # seq 3

    before = client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    assert before.json()["integrity"]["ok"] is True

    # 直接插入一条 seq=5 的事件（跳过 seq 4），行自洽但链断（append-only
    # 触发器禁止删/改，故用「跳号插入」模拟缺行）。
    db = get_session()
    last = provenance_ledger.append_event(
        db,
        ledger="cust-001",
        type="dataset.correction.added",
        actor={"kind": "customer", "id": "cust-001", "sig": None},
        subject={"kind": "dataset", "key": "sales_2026"},
        payload={"op": "update", "anchor": "pk:gap"},
    )  # seq 4（正常）
    db.commit()
    gap_seq = last.seq + 2  # seq 6，跳过 seq 5
    ts = envelope.utc_now_iso_z()
    nonce = "0" * 32
    env = envelope.build_envelope(
        ledger="cust-001",
        seq=gap_seq,
        type="dataset.correction.added",
        actor={"kind": "customer", "id": "cust-001", "sig": None},
        subject={"kind": "dataset", "key": "sales_2026"},
        payload={"op": "update", "anchor": "pk:gap2"},
        event_id="evt_gap_marker",
        ts_platform=ts,
        nonce=nonce,
        prev_hash=last.event_hash,
        algo=envelope.HASH_ALGO,
    )
    db.add(
        LedgerEvent(
            id="evt_gap_marker",
            ledger="cust-001",
            seq=gap_seq,
            type="dataset.correction.added",
            ts_platform=ts,
            actor={"kind": "customer", "id": "cust-001", "sig": None},
            subject={"kind": "dataset", "key": "sales_2026"},
            payload={"op": "update", "anchor": "pk:gap2"},
            payload_hash=env["payload_hash"],
            nonce=nonce,
            prev_hash=last.event_hash,
            algo=envelope.HASH_ALGO,
            event_hash=envelope.event_hash(env),
        )
    )
    db.commit()
    db.close()

    after = client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    assert after.json()["integrity"]["ok"] is False


# ------------------------------------------------------------- 调档


def test_tier_switch_persists(provenance_env) -> None:
    client = provenance_env.client
    make_dataset(key="sales_2026")

    resp = client.post(
        "/api/v1/provenance/datasets/sales_2026/tier",
        json={"tier": "anchored_batch"},
        headers=CUSTOMER_A,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"key": "sales_2026", "tier": "anchored_batch"}

    status = client.get(
        "/api/v1/provenance/datasets/sales_2026/status", headers=CUSTOMER_A
    )
    assert status.json()["tier"] == "anchored_batch"

    # 全档位可调 + 非法档 422 + 跨企业 404 + 缺头 401
    for tier in ("off", "chain_only", "anchored_realtime"):
        switched = client.post(
            "/api/v1/provenance/datasets/sales_2026/tier",
            json={"tier": tier},
            headers=CUSTOMER_A,
        )
        assert switched.status_code == 200
        assert switched.json()["tier"] == tier
    bad = client.post(
        "/api/v1/provenance/datasets/sales_2026/tier",
        json={"tier": "turbo"},
        headers=CUSTOMER_A,
    )
    assert bad.status_code == 422
    stranger = client.post(
        "/api/v1/provenance/datasets/sales_2026/tier",
        json={"tier": "off"},
        headers=CUSTOMER_B,
    )
    assert stranger.status_code == 404
    no_header = client.post(
        "/api/v1/provenance/datasets/sales_2026/tier", json={"tier": "off"}
    )
    assert no_header.status_code == 401


# ------------------------------------------------------------- 概览


def test_overview_reflects_ledger(provenance_env) -> None:
    client = provenance_env.client
    make_dataset(key="sales_2026")

    empty = client.get("/api/v1/provenance/overview", headers=CUSTOMER_A)
    assert empty.status_code == 200
    assert empty.json() == {
        "ledger": "cust-001",
        "last_seq": 0,
        "integrity": {"ok": True, "checked": 0},
        "anchoring": {"backend": "none", "last_sealed_epoch": None, "lag_events": 0},
    }

    ingest(client)
    ingest(client)
    ingest(client, ledger="cust-002")  # 他账本不计入

    resp = client.get("/api/v1/provenance/overview", headers=CUSTOMER_A)
    body = resp.json()
    assert body["last_seq"] == 2
    assert body["integrity"] == {"ok": True, "checked": 2}
    assert body["anchoring"]["backend"] == "none"
    assert body["anchoring"]["last_sealed_epoch"] is None
    assert body["anchoring"]["lag_events"] == 2  # 未封存：全量滞后如实计数

    no_header = client.get("/api/v1/provenance/overview")
    assert no_header.status_code == 401
