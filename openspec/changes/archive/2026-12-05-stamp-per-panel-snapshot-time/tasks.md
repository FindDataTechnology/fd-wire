# Tasks

## 1. 逐面板 as_of

- [x] 1.1 `query_contract._build_snapshot`：返回 `{"columns","rows","as_of"}`，`as_of = <取数成功时刻 ISO>`（函数内 `utc_now`，或从调用方传入单一 `now` 以整轮一致）。
- [x] 1.2 kept / failed 面板保留原快照时**不改**其 `snapshot["as_of"]`（沿用上次成功时间）；旧快照无该字段则保持无（前端显未知）。
- [x] 1.3 保证 `restore_panel_structure`（:241 起）在重建 spec 时**不丢** `snapshot.as_of`。

## 2. 响应逐面板时间（可选但推荐）

- [x] 2.1 `routes.py` 刷新响应 `panels[]` 每项除 `{panel_id,status}` 外带 `as_of`：refreshed→now，kept→该面板旧 snapshot.as_of（无则 null），failed→null。让前端不必再深读 spec。

## 3. 全 kept 行为复核

- [x] 3.1 复核「全 kept（无 query 面板）刷新仍落新版本 + 新整板 refreshed_at」是否应如此：数据没变时是否只是空转落版本。若确认空转，考虑「全 kept 时不前进整板 refreshed_at 或提示『无可刷新面板』」——**单独判断**，不在本 change 强改。

## 4. 验收与负例

- [x] 4.1 单测：一次混合刷新 `{a: refreshed, b: kept}` → `a.snapshot.as_of` 前进、`b.snapshot.as_of` 保持上次值；再刷一次 b 仍 kept → 仍保持。
- [x] 4.2 历史无 `as_of` 的面板 kept → `as_of` 仍缺（不为 null 强填），前端显「未知」。
- [x] 4.3 响应（若加了）逐面板 `as_of` 与 spec 一致。
- [x] 4.4 回归：既有 refreshed/kept/failed 计数、`refreshed_at` 整板时间、502 语义不变；现有测试绿。
- [x] 4.5 与前端 `mark-kept-panels-stale` 对接：前端可据 `snapshot.as_of`（或响应 as_of）显「陈旧·截至 HH:MM」，不再只靠整板 refreshed_at。

## 实现证据

实现在 fd-wire origin/main `a733246`：`query_contract._build_snapshot` 新增 `as_of` 参数并在真正取到数时写入快照；kept 面板沿用原快照的 `as_of`（历史快照没有就不写，前端显「未知」）；刷新响应 `panels[]` 回带 `as_of`（refreshed=now，kept=旧值）。routes.py 传 `now=service.utc_now_iso()`。测试 `api/tests/test_query_contract.py::TestPerPanelAsOf` 3 例（refreshed 前进 / kept 保留旧值 / 历史无值不冒充），全文件 45 passed。
