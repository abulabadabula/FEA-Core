# M21：分析网格与结构对象映射——代码生成提示词

阶段：P2；相对工作量：XL（不是工期承诺）。

前置模块：[M07](M07-validation-compilation.md)、[M12](M12-artifact-storage.md)、[M20](M20-plane-continuum-elements.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

实现结构对象到分析网格的确定性编译与双向映射，避免使用渲染三角化替代 FE 网格。

## 代码归属

preprocessing/meshing/、domain/mesh/、infrastructure/mesh_artifacts/、tests/numerical/meshing/。

## 接口与数据责任

MeshRequest/AnalysisMesh/MeshQualityReport/EntityMap；输入源 revision/geometry，输出不可变网格、生成器/参数/seed/hash。

## 实施步骤

1. 第一子阶段验证已有显式三/四节点 area 网格；第二阶段对受支持简单平面区域生成网格；洞口/任意复杂面只有有验收后才启用。
2. 实现面积/长度、方向、Jacobian、长宽比、退化与连通性检查，尺度容差有单位，不固定用任意绝对阈值。
3. 编译相邻面公共边、梁内部节点与荷载/截面不连续位置，保证兼容拓扑；若不能保证，拒绝而不是显示正常但未连接。
4. 保留 source geometry→FE nodes/elements→render topology 的多对多 mapping，插值和结果查询可回源对象。
5. 网格设置/版本/seed 进入 hash，文件通过 M12 保存；不能将低质量网格列为成功发布。
6. 若选外部 mesher，锁版本/许可证/平台支持，用隔离 adapter 接入，不让外部程序直接访问数据库。

## 必须通过的验收

- 相同输入/settings 得到确定网格/映射，源 revision 不变；改变尺寸/算法版本使缓存失效。
- 相邻区域和边界梁的兼容连接由拓扑测试证明，不能只看图片。
- 带洞/凹域/非共面/退化面按当前能力明确支持或拒绝；质量报告定位源实体。
- 网格细化用 M20 基准验证收敛，渲染网格和分析网格 ID 不混用。

## 范围边界

不默许坐标重合自动刚接，不以渲染三角形质量证明计算网格，不强行支持任意 CAD。

## 交付与下一模块

网格生成/验证能力、映射文件、质量阈值依据和供 M23/M33/M34 使用的契约。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

