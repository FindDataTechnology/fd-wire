# Proposal

## Why

本体控制台的实体迷你图谱（`EntityMiniGraph`）能画节点/边并点击打开实体，但**悬停时无聚焦**：边多时难看清某个实体连着谁。且该图在「0 实体」现状下不显示，呈现层质量清单仍应记录这一交互项。

## What Changes

- 悬停实体节点时：高亮其**关联边**（sky），其余节点与边淡出；移开恢复。不改变布局、点击打开实体、空态、ACL/契约。

## Capabilities

### Modified Capabilities

- `ontology-console-surface-quality`: 新增「关系图悬停聚焦」要求——悬停节点高亮其关联边、其余淡出；不改布局与点击行为。

## Impact

- `web/src/console/EntitiesPage.tsx` 的 `EntityMiniGraph` 组件；零契约变更（`entity-layer` API、ACL、动作闸不动）。
