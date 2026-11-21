# M24：自有 3D 梁与 Timoshenko 扩展——代码生成提示词

阶段：P2/P3可选；相对工作量：XL（不是工期承诺）。

前置模块：[M09](M09-native-2d-frame.md)、[M10](M10-pynite-3d-frame.md)、[M11](M11-postprocessing-quality.md)、[M22](M22-mpc-connections.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

按产品需要扩展自有空间梁及 Timoshenko 梁，保留 Pynite 作为独立对照，减少长期引擎耦合。

## 代码归属

solvers/native/elements/frame3d/、solvers/native/elements/timoshenko/、postprocessing/frames/、tests/numerical/native3d/。

## 接口与数据责任

frame3d 每节点六 DOF、局部轴与 A/Iy/Iz/J/G；Timoshenko 需要明确的 Ay/Az 或等效剪切修正参数，不能含糊混用。

## 实施步骤

1. 先实现 3D Euler–Bernoulli 梁，复用稀疏组装/边界和端释放恢复；扭转采用明确 Saint-Venant 假设。
2. 实现参考向量与轴角的稳定右手局部系，近共线备用轴确定且可追溯；非对称截面超范围时拒绝。
3. 对照 Pynite 与独立解析题检查轴向、两个弯曲方向、扭转和局部释放。
4. 再实现 Timoshenko 2D/3D 中明确选择的子集，处理剪切参数和剪切锁死，保持 formulation 可选择。
5. 导入器/section schema 按需要增量扩展剪切参数，不能按缺失时任意补1处理。
6. 为每类 formulation 发布独立 capability，旧 Euler–Bernoulli 结果不因默认算法切换改变。

## 必须通过的验收

- 空间旋转不变性、圆杆扭转、双轴弯曲、非零位移与释放满足独立答案。
- 长细梁向 Euler–Bernoulli 极限收敛，短深梁剪切贡献与独立基准匹配。
- 局部轴近共线稳定；Iy/Iz 交换、单位混淆可被反例抓出。
- 缺剪切属性和未支持翘曲/剪心效应明确拒绝/限制。

## 范围边界

此模块不是 P1 必需；不承诺通用翘曲、任意非对称截面或全材料非线性。

## 交付与下一模块

自有 3D/Timoshenko 能力、适用边界和跨引擎差异解释，供质量/动力模块按需接入。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

