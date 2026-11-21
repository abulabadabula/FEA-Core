# M30：截面选型与尺寸优化——代码生成提示词

阶段：P3；相对工作量：XL（不是工期承诺）。

前置模块：[M11](M11-postprocessing-quality.md)、[M13](M13-durable-jobs.md)、[M14](M14-isolated-workers.md)、[M19](M19-model-proposals-templates.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

实现可以直接由 API 使用的截面选型/尺寸优化服务，AI 只作为可选输入和解释入口。

## 代码归属

optimization/、application/optimization_studies/、migrations/、api/optimization_routes/、tests/integration/optimization/。

## 接口与数据责任

Study(baseline,variables,objectives,constraints,protected_domains,algorithm,seed,budget)、Candidate(revision,job,result,feasibility,metrics)、checkpoint 与终止状态。

## 实施步骤

1. 先实现小离散目录枚举和明确分组，再加入一种合适的连续尺寸方法；变量/目标/限值/单位由 schema 校验，材料/荷载/支座等受保护。
2. 冻结 baseline、工况、目标函数版本、成本/碳数据来源、允许目录和范围；baseline 真实计算，用户未给工程限值时不编造。
3. 候选用 M19 确定性命令生成新 revision，调用共享 job/结果服务；不能直接调用私有 solver 绕过租户限额。
4. 按 hash 去重与缓存，预算原子预留/结算覆盖失败/重试/最终复核，限制 candidate 数/并行/时间/费用；明确暂停、取消、恢复和 RNG 状态。
5. 仅合格 FEA 结果计算目标/约束，NaN/失败候选记 failed/unknown/infeasible，不记零应力。规范约束依赖 M32 已验证插件，未提供时仅做响应约束并如实标注。
6. 终止后为最佳候选预留完整复核预算，重算全部工况/自重/质量；输出控制约束/裕度/基线对比/Pareto/搜索覆盖，采用候选需新 revision 与 ETag 检查。

## 必须通过的验收

- 小目录可用穷举独立确认最优可行候选；所有候选不合格时明确无可行解。
- 优化不能改荷载/支座/约束阈值，目录外值、越权 group 与模糊单位拒绝。
- 并发重试不突破总预算；暂停/恢复继续相同问题、记录和 RNG 序列。
- 最终候选真实 FEA 复核，通过与否可追溯；部分搜索不宣称全局最优。

## 范围边界

不以 AI 预测替代验算，不默认全局连续可微，不在此模块实现拓扑/代理模型。

## 交付与下一模块

Study API、可复现例子、候选审计、目标函数/约束来源及最终复核证据。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

