# M20：2D 平面应力和应变单元——代码生成提示词

阶段：P2；相对工作量：XL（不是工期承诺）。

前置模块：[M09](M09-native-2d-frame.md)、[M11](M11-postprocessing-quality.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

实现真实的 CST 三角形与 Q4 平面应力/应变线弹性单元，扩展自有内核。

## 代码归属

solvers/native/elements/plane/、preprocessing/validation/plane/、postprocessing/plane/、tests/numerical/plane/。

## 接口与数据责任

每节点 UX/UY，明确 thickness、plane stress/strain、材料矩阵、积分点与应力位置；沿用稀疏组装/结果质量契约。

## 实施步骤

1. 按子阶段先 CST、再 Q4，分别记录本构矩阵、形函数、B 矩阵、积分与节点方向；只启用通过验收者。
2. 实现 Jacobian、退化/扭曲、材料/厚度范围检查；节点方向的合法规范化须记录映射，不把负 Jacobian 静默绝对值化。
3. 体力 N/m³ 乘厚度积分，边界牵引作为不同荷载 kind；支持等效节点荷载与能量/力平衡。
4. 采用适合的积分规则并说明近不可压缩 plane strain、剪切/体积锁死的限制；不把随意减缩积分作为通用修复。
5. 恢复积分点应变/应力，plane strain 正确恢复 sigma_zz；外推/平滑标为派生字段并保留原始值。
6. 接入 frame/plane 混合有效 DOF，但不能让膜单元共享本来没有的转动刚度；实际刚接由 M22。

## 必须通过的验收

- 常应变 patch test、刚体运动零应变、厚度/材料缩放、网格细化收敛通过。
- CST/Q4 的均匀拉伸、剪切及体力平衡与独立基准相符。
- plane stress/strain 差异及 sigma_zz 用本构解析检查，节点方向/扭曲错误可定位。
- 纯面单元无虚假 RZ，混合节点不删除真实机构。

## 范围边界

不实现板弯曲、3D shell、通用非线性或未经验证的 reduced-integration stabilization。

## 交付与下一模块

单元 formulation/限制、patch/convergence 证据、应力结果语义和 capability 更新。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

