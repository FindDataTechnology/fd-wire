# Proposal

## Why

看板面板的数据新鲜度**只有整板一个 `refreshed_at`**，没有逐面板时间戳。于是「刷新时某面板查询失败→保留旧快照（kept）」与「真刷新（refreshed）」在数据上无法区分新鲜度：整个 spec 的 `refreshed_at` 一律前进，kept 面板的旧 `snapshot` 也被打上「刚刷新」的时间。

源码取证（`fd-wire/api/fd_wire_api/artifacts/`）：

- `query_contract._build_snapshot`（:225-264）产出的面板快照是 `{"columns", "rows"}`——**不含 `as_of`/取数时刻**。
- `routes.py` 刷新端点（:517-519）：`refreshed_at = service.utc_now_iso(); new_spec["refreshed_at"] = refreshed_at`——**整板级**，写进 spec 一次；逐面板 `results` 只带 `status`（refreshed/kept/failed），不带时间。
- `kept` 面板（无 query 或 query 失败保留原快照，`query_contract.py:297` / `:307-319`）的 `snapshot` **保持不变**，但 spec 级 `refreshed_at` 仍前进。
- 全 kept（`plan` 空、0 failed）时不会 502（`if plan and refreshed == 0` 只在有 query 面板时拦），会照常落新版本 + 新 `refreshed_at`。

后果：前端（本会话 `mark-kept-panels-stale` 那条）**想标「这个面板数据截至何时」也没数据可标**——只有整板时间。一个混合刷新里，kept 面板带着上次的快照却顶着一个「刚刷新」的整板时间戳，owner / 分享截图无法知道某个数字其实停在更早。正确的新鲜度必须**逐面板**记录取数时刻。

## What Changes

给每个面板快照打**逐面板取数时间**，让「这一刻真的取过数」与「沿用旧快照」在数据层就可区分：

1. **`_build_snapshot` 写入 `as_of`**：成功取数的快照带 `snapshot["as_of"] = <now ISO>`（取数时刻，非落盘时刻）。
2. **kept 面板保留旧 `as_of`**：query 失败/无 query 保留原快照时，**不动**其 `as_of`（沿用上次成功取数的时间）。若旧快照无 `as_of`（历史数据），如实留空，前端显「时间未知」不猜。
3. **整板 `refreshed_at` 语义澄清**：它=「本轮刷新动作发生时刻」，保留；但**面板新鲜以 `snapshot.as_of` 为准**。读面/前端据此逐面板显陈旧（本会话 `mark-kept-panels-stale` 的前端消费点）。
4. **（可选）响应回带逐面板时间**：刷新响应的 `panels[]` 除 `status` 外带 `as_of`（refreshed=now，kept=旧值），让前端无需再读 spec 即可标陈旧。

## Impact

- 能力：`wire-dashboard-query-contract`、看板数据新鲜度的真源。
- 文件：`api/fd_wire_api/artifacts/query_contract.py`（`_build_snapshot` 加 `as_of`；kept 保留旧值）、`routes.py`（可选：响应逐面板回带 `as_of`；全 kept 是否仍落版本的行为复核）、schemas（若加字段）。
- 真源：新增 per-panel `as_of` 是**向后兼容的新字段**（旧快照无则空，前端显「未知」）；整板 `refreshed_at` 保留。不改查询/引擎语义。
- 风险：低—中——加字段 + 时间语义。要回归：真刷新的面板 `as_of` 前进；kept 面板 `as_of` 不变；历史无 `as_of` 的面板显「未知」不误标新鲜；整板 `refreshed_at` 仍前进。
- 负例自证：一次刷新 `{a: refreshed, b: kept(b 上次 as_of=T0)}` → a.snapshot.as_of≈now、b.snapshot.as_of==T0 未动；再刷一次 a 仍成功、b 仍 kept → b.as_of 仍 T0。前端据 b.as_of<now 显「陈旧·截至 T0」。
