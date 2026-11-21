# M29：AI 编排、工具网关与证据——代码生成提示词

阶段：P2/P3；相对工作量：L（不是工期承诺）。

前置模块：[M15](M15-rest-events-results.md)、[M16](M16-sdk-frontend-integration.md)、[M19](M19-model-proposals-templates.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

实现内置 AI 编排与外部 Agent 工具入口，复用平台服务、权限、预算和确定性证据。

## 代码归属

agents/、application/agent_runs/、infrastructure/llm_providers/、api/agent_routes/、migrations/、tests/security/agents/、tests/contracts/tools/。

## 接口与数据责任

AgentRun/ToolCall/AuthorizationScope/Evidence；工具 schema 与既有应用服务共享，REST/SDK/MCP wrapper 不拥有额外权限。

## 实施步骤

1. 先实现不依赖 LLM 的类型化工具网关，覆盖摘要/查询/检查/proposal/plan/job/status/cancel/result；权限和预算由服务器注入，不能采信模型自报 tenant。
2. 建立可替换 LLM provider 与配置，最小化上下文，不自动发送完整模型/图纸；支持关闭 AI 和本地 provider，不影响基本求解。
3. 实现持久 agent_run 状态、工具幂等、waiting_for_job 与事件恢复；对话断开无需 LLM 空转等待，恢复查询原 job。
4. 按子阶段先只读/结果解释，再提案，再授权求解；使用 M19 diff/base/ETag，既有授权内自动执行，超范围形成具体提案后按政策请求输入。
5. 答案中的工程数值由 result query 结构化数据引用，保存 result/revision/case/entity/unit/evidence；没有结果不生成假值，区分谱/模态和静力。
6. 优化工具仅在 M30 已存在且 scope 允许时开放；MCP 若提供只包装同一服务和认证。针对 metadata/PDF/log 注入保持数据与指令分离。

## 必须通过的验收

- 工具越权、跨租户缓存/记忆、伪造 tenant、超预算和提示注入被服务端阻断。
- 用户要求算已授权模型时直接建真实 job，重试不重复提交；LLM/provider 断线不丢状态。
- 没有 result 时不声称得到数值；每条关键数值可追到 query 和原始精度数据。
- 只读模式不改模型，提案冲突不覆盖 main；未实现优化/规范工具不虚报可用。

## 范围边界

不提供 execute_python/run_sql/shell 通用工具，不让 LLM 代替目标函数/求解器，不默认启动多个互相对话的 Agent。

## 交付与下一模块

工具 schema、授权/外传策略、Agent 回归集、真实闭环例子与 provider 配置。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

