# Proposal

## Why

看板（dashboard）刷新后，查询失败的面板数据会被「保留」（status `kept`），但**保留的面板在画面上与刚刷新成功的一模一样**——看图的人（含分享截图）分不清哪几个数字是旧的。

真机/源码取证（`fd-wire/web/src/console/dashboard/`）：

- 刷新响应带逐面板结果与 `refreshed_at`（`DashboardPane.test.tsx` 里 `{version, refreshed_at, panels:[{panel_id, status: "refreshed"|"kept"|"failed"}]}`）。
- 但 `DashboardPane.tsx` **只把 `kept` 用在一个聚合句**「成功 N / 保留 M / 失败 K」（:173）。`failed` 有逐条失败清单（`dashboard-refresh-failures`），而 **`kept` 面板在画面上没有任何标记**。
- 渲染链：`DashboardPane` → `<DashboardRenderer spec={detail.spec} toolbar />`，`DashboardRenderer` 的 props 只有 `{spec, toolbar}`——**不接受** `kept`/`refreshed_at`/staleness，按 spec 原样渲染每个面板（:88-92），没有任何陈旧提示。

后果：一次刷新里有面板查询失败、数据保留（很常见：某源超时/暂时不可用），owner 看板、分享出去的截图、导出的图片都显示「完整、正常」的一组数字，其中一部分其实是上次的旧值且不知道旧到何时。这与本会话在 `fd-open-data-mcp` 发现的「零送达记 ok」是同一「假绿」家族在看板读面的延伸：闭环的上游诚实地说了「保留 M」，但**最终用户看到的画面把保留数据伪装成新鲜数据**。

## What Changes

让「保留 / 陈旧」在**面板本身**可见，而不只在聚合句里：

1. **逐面板陈旧标记**：刷新后 `kept` 的面板，在其面板上显示一个陈旧徽标（如「陈旧 · 数据截至 HH:MM」），用刷新响应的 `refreshed_at`（该面板上次真正取数的时间；若响应给逐面板时间则用之）。`failed` 面板已如实标红，`kept` 需补同等的可见性。
2. **时间来源诚实**：若响应只有整体 `refreshed_at`、无逐面板时间，则对 `kept` 面板显「本轮未刷新 · 上次约 HH:MM（整体刷新时点）」并把不确定性讲清，不假装精确。
3. **分享/导出一致**：导出的图片、分享页（`DashboardRenderer` 的 toolbar/分享模式）同样带陈旧标记——否则分享出去的截图仍误导。
4. **实现**：`DashboardPane` 把刷新结果的 per-panel `status` + `refreshed_at` 传给 `DashboardRenderer`（新增可选 props，如 `panelStatus?: Record<panelId,{kept:boolean, asOf?:string}>`），`DashboardRenderer` 在对应面板角标渲染陈旧态；`toolbar`/分享模式不剥离该标记。

## Impact

- 能力：`wire-dashboard-renderer`、看板读面的数据新鲜度诚实。
- 文件：`fd-wire/web/src/console/dashboard/DashboardPane.tsx`（把 per-panel 状态 + refreshed_at 传给渲染器）、`DashboardRenderer.tsx`（新增可选 staleness props + 面板陈旧徽标）、分享/导出路径、locale。
- 真源：不改刷新后端；`kept`/`refreshed_at` 已在响应里。只改前端呈现（把已有信息露到面板上）。
- 风险：低—中——纯呈现。要回归：全部 `refreshed` 时无陈旧标记（不误标）；`kept` 面板显陈旧 + 时点；`failed` 仍显失败；分享/导出图也带标；无刷新历史（首次渲染）不被误标。
- 负例自证：刷新响应 `panels:[{a:"refreshed"},{b:"kept"}]` + `refreshed_at` → 面板 b 显「陈旧·截至 HH:MM」、a 不显；导出图片里 b 仍带该标；全 refreshed → 无任何陈旧标。
