"""cell 配给身份（change wire-cell-provision-identity）。

DB-free：只验证 admin 升档入队把确定性短 id `c<id>` 作为 cell customer_id，
而不是会撞 cell-manager 白名单的显示名（email/中文名）。
"""
from __future__ import annotations

import fd_wire_api.cell_provision.db as cpdb
import fd_wire_api.cell_provision.notifications as cpnotify
import fd_wire_api.cell_provision.service as cpsvc
from fd_wire_api.admin.routes import _enqueue_cell_provision_best_effort


def test_enqueue_uses_customer_ref_not_display_name(monkeypatch):
    captured: dict[str, str] = {}

    class _Row:
        id = 1
        state = "queued"

    class _Res:
        created = True
        requeued = False
        row = _Row()

    class _DB:
        def close(self):
            pass

    monkeypatch.setattr(cpdb, "new_session", lambda: _DB())
    monkeypatch.setattr(cpsvc, "enqueue",
                        lambda db, customer_id: (captured.__setitem__("id", customer_id), _Res())[1])
    monkeypatch.setattr(cpnotify, "notify_provision_enqueued", lambda row: None)

    _enqueue_cell_provision_best_effort("alice@example.com", "c42")
    assert captured["id"] == "c42"          # 不是 email
