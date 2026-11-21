# R25：不依赖LLM的类型化工具网关与审阅入口

日期：2026-11-01。阶段：G 智能与工程业务。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)、[R05](R05-native-frame-static-e2e.md)、[R24](R24-lifecycle-backup-recovery.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M05](../../../backend/prompts/M05-identity-authorization.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M29](../../../backend/prompts/M29-ai-orchestrator-tools.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M29-ai-orchestrator-tools.md](../../../backend/prompts/M29-ai-orchestrator-tools.md)
- [backend/src/fea_backend/application](../../../backend/src/fea_backend/application)
- [backend/docs/clients.md](../../../backend/docs/clients.md)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)

## 本步目标

先交付确定性工具服务，供用户、外部客户端及后续Agent复用已有平台权限和原生任务。

## 后端实施

- 覆盖模型摘要/检查、proposal/diff/apply、原生plan/job/status/cancel和结果查询；工具输入输出复用现有服务契约。
- 主体/租户/项目/范围/预算由服务器注入，不信任模型自报身份；写入通过M19并校验base/ETag。
- 幂等、工具调用审计和证据指向revision/result/case/entity/unit；不暴露任意Python/SQL/shell入口。

## 前端实施

- 提供最小工具操作与提案审阅/应用入口，展示范围、差异、验证和原生计划；保持现有建模编辑语义。
- 没有AI provider也可完成工具检查和提案流程，错误/授权范围对用户明确。

## 必须通过的验收

- 实际调用现有API/数据库/原生job，无mock数值；工具和手动操作得到同一冻结版本结果。
- 越权/撤权/陈旧ETag/重复调用/预算及恶意metadata注入拒绝。
- proposal干运行不改head、应用原子、审计与生命周期引用可恢复。

## 范围与停止条件

- 本步不通过安装某个LLM SDK就宣称Agent完成；MCP如提供，仅包装同一网关与认证。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R25.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
