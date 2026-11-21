# 自有三维内核：多层静力、楼层与墙肢汇总

使用 `native-connected-3d` `/3`，编译设置继续为
`constraint_policy=spatial_rigid_3d`、`shell_policy=planar_surface_cartesian`。
完整模型与请求位于 [native-building](../examples/native-building/README.md)。

## 输入

在 CanonicalModel 增加可选 `building`：

```json
{
  "id": "building", "base_elevation": 0,
  "stories": [{
    "id": "story1", "elevation": 3,
    "reference_node_id": "c0_1", "diaphragm_id": "floor1", "origin_xy": [0, 0],
    "drift_pairs": [{"id": "monitor0", "top_node_id": "c0_1", "bottom_node_id": "c0_0"}]
  }],
  "piers": [{"id": "pierX_1", "story_id": "story1", "element_ids": ["wallX0_0"]}]
}
```

片段中的节点、约束、面单元必须在同一模型内存在。楼层严格递增，
主节点具有 UX/UY/UZ/RZ；监测点顶节点属于该刚性楼盖，底节点在相邻下层，
两者全局 XY 对齐。首层底标高为 base_elevation。节点和有限元活动自由度
保持物理含义，不补虚拟支座或钻转刚度。

墙肢可以是相连的多个竖向 Cartesian 膜/壳面片，包括相邻转角墙面；必须
覆盖该层顶底、沿完整边连通，不能跨层或在不同墙肢重复选择同一面单元。
楼层切面不能穿过未分段弹性杆件/壳内部；刚性端区使用显式真实几何。

## 输出字段

| output_fields | 单位 | 含义 |
| --- | --- | --- |
| story_translation | m | 声明楼层主节点 UX/UY/UZ，不是质心平均位移 |
| story_rotation | rad | XY 刚性楼盖绕全局 Z 的转角 |
| story_drift | m | 各监测对顶减底的 DX/DY |
| story_drift_ratio | 1 | DX/DY 除以实际声明层高 |
| story_max_drift_ratio | 1 | 每方向绝对值最大的监测对，有符号标量、各自控制位置 |
| story_force | N | 该层底切面上部对下部的 FX/FY/FZ，FX/FY 为层剪力 |
| story_moment | N*m | 同切面 MX/MY/MZ，分别包含倾覆与扭转作用 |
| pier_force | N | 墙肢顶、底网格接口的 FX/FY/FZ |
| pier_moment | N*m | 墙肢顶、底接口关于声明原点的 MX/MY/MZ |

所有汇总使用全局轴，`coordinates` 表示主节点/监测顶节点或力矩参考点。
`building_location` 包含 building/story/definition ID、标高、层高、计算依据、
top/bottom/monitor/level 接口以及适用的主节点或监测对。`ResultControl` 保留
控制位置。`story_max_drift_ratio` 同一行包含 DX/DY 两个标量，明确标记
`co_occurring_vector=false`，各自的节点与坐标保存在 `building_controls`。
最大值行无共同 `coordinates`；X/Y 可能来自不同位置，不是同一点的同时响应。
分量查询保留控制元数据，按 `component` 匹配；summary 的控制值直接给出实际位置。

沿用已有结果查询入口，`entity_ids=["story2"]` 或 `["pierX_1"]`，
`components=["FX"]`、`["MY"]` 等；墙肢顶底由返回元数据区分。
支持有符号源静力线性组合；现有壳后处理派生组合/envelope 仍关闭。

## 核验与限制

三层双柱算例用连续悬臂解析位移核验；框架—双向墙算例有周边梁柱、
三层刚性楼盖、扭矩和墙肢；另有刚性端区、自重、均布杆荷载版本。
网格 1/2/4 细分验证柔度收敛趋势，并不等同于 ETABS 对标或精度认证。
平衡式、符号和荷载分侧约定见 [ADR 0016](adr/0016-building-static-aggregation.md)。
当前仍是已有规模上限内的小模型线弹性静力，不提供规范设计判定、自动楼层/
墙肢识别、动力、二阶、混凝土非线性或任意穿单元截面积分。
