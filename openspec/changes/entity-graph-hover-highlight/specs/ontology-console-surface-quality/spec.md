# Spec Delta

## ADDED Requirements

### Requirement: 关系图悬停聚焦

实体迷你图谱 SHALL 在悬停某实体节点时高亮该节点的关联边（两端之一为该节点的边），并淡出其余节点与边；移开恢复。悬停聚焦 SHALL NOT 改变布局、实体打开行为、空态或 ACL/契约语义。

#### Scenario: 悬停高亮关联边

- **WHEN** 悬停实体图谱中的某节点
- **THEN** 与该节点相连的边高亮，非相邻节点与边淡出

#### Scenario: 移开恢复

- **WHEN** 指针离开该节点
- **THEN** 高亮与淡出复原

#### Scenario: 零契约变更

- **WHEN** 应用悬停聚焦改动
- **THEN** `entity-layer` API、ACL 判序、动作闸语义不变
