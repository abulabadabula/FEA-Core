# R30：按发布范围汇总原生前后端验收与交付

日期：2026-11-01。阶段：F 平台与交付。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R01](R01-native-baseline-capability.md)、[R02](R02-native-only-validation.md)、[R05](R05-native-frame-static-e2e.md)、[R06](R06-native-plane-shell-e2e.md)、[R07](R07-connections-building-ui.md)、[R22](R22-native-install-runtime.md)、[R23](R23-native-reliability-release-tests.md)、[R24](R24-lifecycle-backup-recovery.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M00](../../../backend/prompts/M00-inventory-decisions.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/DevelopmentPlan.md](../../../backend/DevelopmentPlan.md)
- [backend/implementation-status.md](../../../backend/implementation-status.md)
- [backend/docs/release](../../../backend/docs/release)
- [backend/docs/runtime.md](../../../backend/docs/runtime.md)
- [frontend/AGENTS.md](../../../frontend/AGENTS.md)

## 本步目标

按明确选定的静力、动力、非线性或业务发布范围汇总验收，允许分里程碑交付而不等待所有专题。

## 后端实施

- 建立发布profile清单：声明具体引擎/分析/几何/材料/荷载/输出/规模/平台及各步骤证据；旧模块状态与新R/X步骤同时可追溯。
- 只纳入依赖已实际完成的功能，验证本次源码/安装/锁/迁移/契约/测试证据一致；Pynite/FEMaster绝不进入验收。
- 基于原G1-N/D/S/L/U/R和所选G2/G3实际检查，资源/故障/权限/恢复/支持矩阵明确；用户审阅前只标READY_FOR_REVIEW。
- 更新启动/升级/恢复、运维与发布限制，云环境只有X08真实通过才标可用；保留所有失败/分轮证据。

## 前端实施

- 对发布profile中的每种已选能力执行实际浏览器建模/保存/审阅/任务/结果闭环及旧工程/共享GUI回归。
- 只呈现真实已开放能力，未知/不支持状态准确；新分析与规范/AI分清产品边界。

## 必须通过的验收

- 同一冻结源码的原生profile完整回归、关键PG/隔离、无vendor安装与真实浏览器证据。
- 下载/恢复后版本与checksum一致，撤权/取消/崩溃/超限均无错误发布。
- 里程碑必须列passed/failed/excluded/not-run及平台差异，禁止“全部完成”掩盖未选专题或未运行环境。

## 范围与停止条件

- R30可在S1/S2/S3/S4分别执行，不要求先做完R25–R29或X专题；选入的功能则必须满足其全部前置与验收。
- 本prompt不自动提交/推送/生产部署；实际部署和真实数据切换需具体可审阅方案及相应授权。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R30.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
