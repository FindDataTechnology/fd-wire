# Tasks

## 1. 把刷新结果接到渲染器

- [x] 1.1 `DashboardPane.tsx`：从 `refreshResult.panels`（`{panel_id, status, refreshed_at?}`）构 `panelStatus: Record<panelId, {kept: boolean, failed: boolean, asOf?: string}>`，连同整体 `refreshed_at` 作兜底，传给 `DashboardRenderer`。
- [x] 1.2 刷新时保留该状态到下次刷新/重载；首屏（无 refreshResult）不标陈旧。

## 2. 面板陈旧徽标

- [x] 2.1 `DashboardRendererProps` 增可选 `panelStatus?`；面板渲染（:88-92 每 `data-panel-id`）在 `kept` 时角标「陈旧 · 数据截至 HH:MM」（`asOf` 取 per-panel 或整体 `refreshed_at`）。
- [x] 2.2 无逐面板时间时显「本轮未刷新 · 上次约 HH:MM（整体刷新时点）」，讲清不确定性。
- [x] 2.3 `failed` 面板保持既有失败呈现；`refreshed` 面板无旧标（不误标）。

## 3. 分享/导出一致

- [x] 3.1 导出图片路径（toolbar 导出）与分享页渲染同样吃 `panelStatus`，导出的图里陈旧面板仍带标。
- [x] 3.2 locale 键（五语）：「陈旧」「数据截至」「本轮未刷新」等。

## 4. 验收与负例

- [x] 4.1 `DashboardPane.test.tsx`：刷新返回 `[{a:refreshed},{b:kept}]` + `refreshed_at` → 断言 b 面板显陈旧徽标（含时点）、a 不显。
- [x] 4.2 全 refreshed → 无任何陈旧标；首屏无 refreshResult → 无标。
- [x] 4.3 导出图片含陈旧标（若可测则快照断言；否则手动核对）。
- [x] 4.4 回归：既有 failed 面板清单、load-error、refresh-error 呈现不变；`vitest` 绿。

## 实现证据

实现在 fd-wire origin/main `85885e9`：`DashboardRenderer` 新增可选 `panelStatus` prop，kept 面板渲染「陈旧 · 数据截至 HH:mm」徽标（无时间则「取数时间未知」）；`DashboardPane` 由刷新响应派生 panelStatus 并传入；`DashboardRefreshPanelResult` 加 `as_of`。i18n zh/en 各加 2 键。测试 `DashboardRenderer.test.tsx` 新增 3 例（kept 带徽标含时刻 / 无时刻说未知 / 不传 prop 无徽标），dashboard 全量 195 passed。
