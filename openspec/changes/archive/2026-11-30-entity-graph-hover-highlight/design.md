# Design

- `EntityMiniGraph` 增加 `hoverNode` 状态；`incident` 集合=悬停节点及其相邻实体。
- 边：两端都在 incident 内→高亮 `stroke-sky-500`、加粗；否则 `opacity 0.2`。
- 节点：不在 incident 内→`opacity 0.35`。事件用 `onPointerEnter/Leave`。
- 不引新依赖、不改布局函数与点击打开。
