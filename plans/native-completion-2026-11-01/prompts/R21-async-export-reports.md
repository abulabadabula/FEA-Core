# R21：异步查询、导出与可追溯报告

日期：2026-11-01。阶段：F 平台与交付。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R08](R08-indexed-results-foundation.md)、[R09](R09-static-result-viewer.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M12](../../../backend/prompts/M12-artifact-storage.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/api/results.py](../../../backend/src/fea_backend/api/results.py)
- [backend/src/fea_backend/application/result_queries](../../../backend/src/fea_backend/application/result_queries)
- [backend/src/fea_backend/infrastructure/artifacts](../../../backend/src/fea_backend/infrastructure/artifacts)
- [backend/docs/api.md](../../../backend/docs/api.md)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)

## 本步目标

把现有501导出接口补成真实有预算的任务，并提供用户可下载和复核的结果报告。

## 后端实施

- 在同一持久队列实现长查询/导出任务类型、权限/预算/幂等/取消/原子artifact发布，不另建后台字典。
- 先选CSV与一种明确的工程交换/报告格式，实施有界流式写入、字段/单位/版本及checksum。
- 报告从结构化查询填入工程值，包含revision/plan/engine/分析类型、质量、控制工况/时刻/模态、来源与未覆盖验算。
- 先对当前静力profile真实交付，新增模态/谱/时程/非线性时分别扩展对应语义，不预置假数值。

## 前端实施

- 结果页提供有范围选择的导出/报告任务、状态/取消/失败和鉴权下载，保留原结果版本。
- CSV/报告值与精确查询一致；统计峰值、振型倍率、极值时刻和采样说明不得混淆。

## 必须通过的验收

- 导出超过单页数据的实际梁壳结果，逐分量/单位/来源与原查询比对。
- 权限撤销、任务取消、DB/文件部分失败、下载篡改/Range和重复请求。
- HTML/PDF若采用，实际渲染并目视验证分页/单位/表格；仅截图不能替代数值一致性。

## 范围与停止条件

- 不在未配置规范时生成设计合格结论；不把LLM撰写的数值作为唯一工程数据。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R21.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
