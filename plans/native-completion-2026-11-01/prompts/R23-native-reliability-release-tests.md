# R23：可靠性、权限、并发与当前版本完整回归

日期：2026-11-01。阶段：F 平台与交付。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R02](R02-native-only-validation.md)、[R08](R08-indexed-results-foundation.md)、[R22](R22-native-install-runtime.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M05](../../../backend/prompts/M05-identity-authorization.md)、[M12](../../../backend/prompts/M12-artifact-storage.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/implementation-notes/M18.md](../../../backend/implementation-notes/M18.md)
- [backend/implementation-notes/M23-planar.md](../../../backend/implementation-notes/M23-planar.md)
- [backend/examples/native-advanced/acceptance.json](../../../backend/examples/native-advanced/acceptance.json)
- [backend/tests/integration/db](../../../backend/tests/integration/db)
- [backend/tests/reliability](../../../backend/tests/reliability)

## 本步目标

为选定的实际原生能力建立可复核发布证据，定位既有并发/进程测试异常并避免虚假全绿。

## 后端实施

- 复现Windows并发测试访问冲突、CPU限额用例偶发行为，区分产品/测试harness/主机因素；不放宽限值或删除断言掩盖。
- 构造两租户多项目的API/RLS/event/artifact/query/cache矩阵，覆盖新增分析入口及提交/心跳/发布fence复核。
- 执行重复提交、取消完成竞争、失lease、进程崩溃、OOM/超时和DB/文件部分失败，核对无错误结果发布。
- 固定原生模型与并发负载记录DOF/nnz/工况/输出、CPU/BLAS/内存和p95，证据绑定同一冻结代码和测试范围。

## 前端实施

- 已有GUI测试和真实浏览器任务恢复/失败/权限状态回归；新分析若已选入发布范围必须扩充真实场景。
- 前端错误和日志保留trace但不泄露token、私有路径或其他租户存在性。

## 必须通过的验收

- 当前原生测试profile全量、关键PG/隔离、实际浏览器与非editable安装，分别报告范围与排除项。
- 并发稳定性有实际执行证据；仅串行通过不能消除并发异常记录。
- 超时/补跑保留两轮证据和精确case集合，不能把部分日志或分轮结果写成单轮完整JUnit。

## 范围与停止条件

- 本步完整指选定原生profile，不执行Pynite专属或依赖vendor的历史测试。
- 远程CI、环境与大模型指标未跑就标未验证，不伪造SLA。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R23.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
