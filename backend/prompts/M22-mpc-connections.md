# M22：多点约束与混合结构连接——代码生成提示词

2026-10-28实施更新：二维Equal/XY diaphragm/Body及连接发现/既有adapter边界子阶段READY_FOR_REVIEW，M22整体PARTIAL。源报告不启用求解；空间MPC和未验壳/实体保持关闭。后续M23先精确formulation评估/ADR。见[最新note](../implementation-notes/M22-connections.md)，下文保留原目标范围。

阶段：P2；相对工作量：XL（不是工期承诺）。

前置模块：[M07](M07-validation-compilation.md)、[M09](M09-native-2d-frame.md)、[M11](M11-postprocessing-quality.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

实现 Equal、XY 刚性楼板、Body 等线性 MPC 与有明确运动学的混合连接。

## 代码归属

preprocessing/constraints/、solvers/native/constraints/、solvers/*_adapter/ 的明确能力扩展、postprocessing/constraint_forces/、tests/numerical/constraints/。

## 接口与数据责任

u=Tq+u0 或经说明的等效约束表示；同一约束只在 compiler 或 adapter 一处施加；K/f/M 的变换与结果恢复一致。

## 实施步骤

1. 先实现 Equal 和非零给定位移兼容性，再实现含偏心的 XY diaphragm，最后 Body；每类独立 feature gate。
2. 检测重复、冗余、矛盾约束、支座冲突和约束循环/秩缺陷；不能粗暴丢方程后宣称已满足。
3. 刚性楼板按位置产生 UX/UY 与 RZ 关系，不能仅把所有平移设相等；记录参考点、平面与约束 DOF。
4. 实现约束后系统、反力/约束力恢复与原 DOF 映射；质量矩阵转化接口供 M25。
5. 描述 frame/plane/shell/solid 混合连接的运动学假设；有偏心的刚臂与简单共节点不同，未支持组合明确拒绝。
6. 为 Pynite adapter 验证它能否表达相同约束，不能把 native 的外部变换简单叠加到引擎内部再约束一次。

## 必须通过的验收

- 偏心楼板转动产生正确平移，不共面的非法 XY diaphragm 拒绝。
- MPC 模型与独立解析/消元小系统相符，非零 u0 右端正确。
- 约束冲突/重复和混合 DOF 机构被识别，力矩/约束反力满足适用平衡。
- 同约束的 native/adapter 路径对照且无重复施加；不支持者能力关闭。

## 范围边界

不引入未验证 penalty 常数或弱弹簧兜底；不在本模块承诺接触/非线性约束。

## 交付与下一模块

约束数学说明、适配器组合能力、恢复信息和 M25 可复用质量变换接口。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

