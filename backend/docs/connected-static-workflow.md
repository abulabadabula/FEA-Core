# 前端空间连接与建筑静力工作流

2026-11-05 R07 增量。复用既有 `native-connected-3d` 和 `spatial_rigid_3d`，不增加数值理论或自动工程识别。当前只覆盖已验证的 Cartesian 匹配壳网格、小位移线弹性静力和显式定义；壳运动空间与几何边界沿用原面能力。

## 输入和保存

- Define → Joint Constraints 编辑 Equal、XY Diaphragm 或 Body。Equal 只连接重合的真实物理 DOF；Diaphragm 显式指定同层参考节点，以参考 UX/UY/RZ 约束从节点 UX/UY，从节点转角独立；Body 对用户选择的真实 DOF 使用线性刚体运动。参考节点必须在组内，并由真实单元提供所需 DOF；约束不会产生地基支承或虚假钻转。节点组通过既有 Assign 显式赋予。
- 选择梁，在左侧 Geometry 输入全局 I/J 偏心（m）及六 DOF 完全刚性端区长度（m）；弹性段必须为正。完全刚性端区不代表部分刚域系数。Section 中明确选择 EB 或 Timoshenko；后者要求截面库具有来源明确、已含剪切修正的 Ay/Az，不能再次乘修正系数或自动退回 EB。
- 梁与壳的 Geometry 提供可选有效刚度、非空 basis 和 `0 < factor ≤ 1` 的通道因子。未指定通道使用契约中性的 1，不推断开裂系数。修正不改变物理截面、厚度、密度、自重；不具备的应变通道仍由服务器拒绝。
- Define → Building Static 显式填写 building ID、基底标高、逐层标高、实际参考节点、既有 XY diaphragm、力矩原点 XY、逐个 top/bottom 漂移监测节点对，以及墙肢的 story 和 shell ID 集合。空白保持待输入，不自动识别楼层、端区、墙肢或监测点。服务器检查真实参考 DOF、相邻高度、监测点 XY 对齐、网格切面和连通墙肢。
- 可选字段随 `{model, library}` source、服务端 revision、导出和既有 undo/redo 保存。几何 Split/Combine 遇显式端几何拒绝，避免错误复制完整端区；不同刚度修正不可合并。删除被建筑或参考节点定义引用的对象前必须先编辑该定义，不能静默丢失引用。Multiple 仍只复制用户选中的对象，不猜测新楼层或新约束。

旧项目省略新增字段仍可读取；进入空间计算时必须通过实际编译检查。source importer 将 `endGeometry`、`stiffnessModifiers`、`referenceNodeId`、`building` 映射至既有 canonical 契约，SI 字段不再次换算；截面库 mm/MPa 和荷载 kN 的转换边界保持原样。

## 分析和结果

Save & Analyze 使用整份冻结模型选择既有原生规则，并在计划中一次施加空间仿射约束。给定支座位移是计划参数，只作用于已有支承，作为所有工况共用的边界基线。质量检查通过后，Worker 才正式发布结果；保存几何不代表分析支持。

离线 `solve-model` 同样使用计划冻结后的 compiler 设置重编译，包括给定位移的规范化次序；不能拿原始未排序列表与冻结哈希比较，也不能跳过完整性检查。R07安装版算例保留原始无序列表作为该修复的实际CLI回归。

连接模型请求 physical support force/moment 与 constraint force/moment；两者分别是地基反力与连接作用。梁 member station 从弹性 I 面起算，生成端面作用带有原梁和原参考节点来源。节点位移、原支座反力仍对应真实原节点。

建筑模型增加楼层 translation/rotation、drift、drift ratio、max drift ratio、切面 force/moment，以及墙肢 top/bottom force/moment。结果表显示 building/story/definition/interface、标高、层高、监测节点和 basis。每方向最大层间位移角保留实际控制点，明确标为独立分量极值，不能作为同时发生的向量。切面/墙肢使用实际单元端作用和 MPC 等贡献，不通过平均壳应力构造截面力。

正式查询保留 revision/plan/attempt、case、单位、物理 DOF mask、结果位置和现有分页。刷新重登恢复原 job；修改当前输入只提示当前模型与冻结 revision 不同，旧结果保持原来源。R08 的索引和 R09 的完整可视化尚待执行。

验收、失败轮及平台限制以 [R07 实施记录](../../plans/native-completion-2026-11-01/implementation-notes/R07.md) 和 `examples/native-completion/R07/acceptance.json` 为准；R02 Windows 完整轮/可靠性缺项继续保留。
