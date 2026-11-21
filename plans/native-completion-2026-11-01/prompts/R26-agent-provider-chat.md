# R26：Agent编排、provider与前端对话闭环

日期：2026-11-01。阶段：G 智能与工程业务。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R25](R25-typed-tools-gateway.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M13](../../../backend/prompts/M13-durable-jobs.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M29](../../../backend/prompts/M29-ai-orchestrator-tools.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/Agent.md](../../../backend/Agent.md)
- [backend/prompts/M29-ai-orchestrator-tools.md](../../../backend/prompts/M29-ai-orchestrator-tools.md)
- [backend/src/fea_backend/application](../../../backend/src/fea_backend/application)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

以类型化网关为唯一工程操作入口，实现可恢复、可关闭的Agent工作流和前端对话。

## 后端实施

- 建立可替换provider配置和持久agent_run/tool状态、幂等、waiting_for_job与恢复，LLM不空转轮询或绕过队列直接求解。
- 按只读解释→提案→已授权原生求解逐能力开启；未知真实工程参数形成缺项，不猜测或自动修改支座。
- 上下文/图纸/模型外传最小化并服从项目设置，基本建模/计算不依赖AI；解释数值来自结构化result evidence。
- 新agent数据补齐权限、保留/备份/GC和预算审计，工具结果和检索文本作为数据而不是指令。

## 前端实施

- 对话、运行状态、提案差异/应用、等待job、取消/恢复及证据跳转贯通，UI不制造假进度或工程数值。
- 断线/刷新恢复已有run/job，支持无provider/关闭AI的正常工作区；保留共享面板布局。

## 必须通过的验收

- 测试provider可验证编排协议，但工程结果必须来自真实原生job；按配置选择实际provider做独立连接验收。
- 注入、越权、数据外传关闭、断线、工具重试、取消、预算耗尽与证据数值一致。
- 未授权范围不执行；既有授权范围内不反复要求确认，写操作经过具体可审阅提案。

## 范围与停止条件

- provider选择/凭据/外传范围未提供时完成可独立部分并标PARTIAL，不假装真实provider或生产接线已验。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R26.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
