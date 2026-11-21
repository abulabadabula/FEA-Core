# M34：形状、拓扑及代理优化——代码生成提示词

阶段：P4专题；相对工作量：XL（不是工期承诺）。

前置模块：[M20](M20-plane-continuum-elements.md)、[M21](M21-analysis-meshing.md)、[M30](M30-section-optimization.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

在既有优化服务上逐步实现形状、拓扑和代理辅助优化，每个专题独立完成数值及几何复核。

## 代码归属

optimization/shape/、optimization/topology/、optimization/surrogates/、tests/numerical/advanced_optimization/。

## 接口与数据责任

继承 Study/Candidate/Budget，额外固定 geometry generator、mesh settings、design/non-design domains、filter/minimum-scale、surrogate training provenance 与不确定度。

## 实施步骤

1. 按 A 形状 → B 拓扑 → C 代理三条独立子阶段推进；每条先确认物理问题与验收，未明确或缺核心算法只交可用前置组件并标部分完成。
2. A：实现有界节点/几何参数、相交/零长度/制造约束与重新网格；几何变化重新计算自重/质量/加载方向，mesh hash 不可复用错误分解。
3. B：从一个已验证 2D 线弹性 compliance+体积约束 SIMP 基准起步，固定设计/非设计域、载荷支座保护、滤波/最小尺度；实现并独立校验灵敏度、优化更新和收敛。
4. 拓扑结果保留密度场和来源，经过阈值/几何重建、重新网格与完整 FEA 才能形成候选构件；尚无构造/规范验算时明确限制。
5. C：用有权限的真实候选数据训练代理，记录训练域/版本/seed/误差/不确定度；只用于筛选/建议，不直接替代最终约束验收。
6. 继承预算/暂停/恢复/最终复核，输出 Pareto/搜索范围、网格依赖与不确定度；不宣称启发式全局最优。

## 必须通过的验收

- 形状更新后连接/荷载保持明确语义，非法几何拒绝，梯度用独立有限差分核查。
- 拓扑基准有独立参考与网格/过滤敏感性测试，checkerboard/网格依赖被监测。
- 代理域外候选受到限制，代理误差不能让不合格设计进入已验证可行解。
- 所有最终候选真实 FEA 复核，预算/租户/保护域不被高级算法绕过。

## 范围边界

不在一个未验证黑盒中同时实现所有优化问题，不把密度云图直接当可施工结构，不用 LLM 提供梯度或数值真值。

## 交付与下一模块

按 A/B/C 分别报告代码、理论/数据来源、基准、有效能力及尚未完成的工程复核。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

