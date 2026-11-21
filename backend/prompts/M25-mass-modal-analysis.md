# M25：质量源、质量矩阵与模态——代码生成提示词

阶段：P3；相对工作量：XL（不是工期承诺）。

前置模块：[M09](M09-native-2d-frame.md)、[M10](M10-pynite-3d-frame.md)、[M11](M11-postprocessing-quality.md)、[M22](M22-mpc-connections.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

建立明确且可追溯的质量源与模态分析，供反应谱和模态时程复用。

## 代码归属

preprocessing/mass/、solvers/native/mass/、solvers/*/modal/、postprocessing/modal/、tests/numerical/modal/。

## 接口与数据责任

MassSourceContributions、质量矩阵模型/版本、ModalCaseResult(频率/归一化/参与系数/有效质量)；模态依赖绑定 revision/mesh/constraints/mass hash。

## 实施步骤

1. 区分质量密度、重力荷载和从荷载换算的质量，记录对象/模式贡献，检测 element mass 与自重重复。
2. 荷载转质量须明确方向投影、符号和 g；不对所有侧向力取绝对值除 g。当前 2D 缺密度时按需求阻断。
3. 实现已支持单元的一致/集中质量子集；通过 M22 同步变换 K/M，处理无质量 DOF 与刚体模态，不直接对奇异 M 套普通 eigensolver。
4. 求解广义特征问题，选择适当稀疏方法，记录容差、模态数与资源上限；近重根按子空间而非逐向量硬比对。
5. 统一模态归一化、符号约定、频率、参与系数与各方向有效质量；不将归一化振型幅值解释为真实位移。
6. 如接入 Pynite modal，验证其质量约定与公共契约一致；不一致时限制而非强行映射。

## 必须通过的验收

- 单/多自由度解析频率、杆/梁基准、质量/刚度缩放规律通过。
- 重复质量贡献、无质量 DOF、负质量/非有限输入和机构给正确诊断。
- 归一化/正交性/参与系数有独立检查，近重根比较考虑模态子空间。
- 重算静力不覆盖模态结果，依赖 hash 改变会使模态缓存失效。

## 范围边界

不把静力组合直接当惯性质量而无转换规则，不自动制造质量，不开始规范谱生成。

## 交付与下一模块

质量贡献报告、模态 result schema/基准、M27/M28 可复用冻结模态依赖。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

