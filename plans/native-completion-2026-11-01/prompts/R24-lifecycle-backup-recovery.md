# R24：结果与依赖生命周期、备份恢复和迁移预演

日期：2026-11-01。阶段：F 平台与交付。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R08](R08-indexed-results-foundation.md)、[R22](R22-native-install-runtime.md)、[R23](R23-native-reliability-release-tests.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M06](../../../backend/prompts/M06-projects-model-revisions.md)、[M12](../../../backend/prompts/M12-artifact-storage.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M17](../../../backend/prompts/M17-local-cloud-deployment.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/implementation-notes/M36.md](../../../backend/implementation-notes/M36.md)
- [backend/src/fea_backend/runtime/lifecycle.py](../../../backend/src/fea_backend/runtime/lifecycle.py)
- [backend/src/fea_backend/infrastructure/artifacts](../../../backend/src/fea_backend/infrastructure/artifacts)
- [backend/docs/lifecycle.md](../../../backend/docs/lifecycle.md)

## 本步目标

把静力/模态/时程分块和缓存等新引用纳入已有保守GC、备份与恢复，保护真实数据。

## 后端实施

- 建立原revision、plan/job/result、modal依赖、时程块、导出和可再生显示缓存的明确引用/保留规则。
- GC保持dry-run、活动lease/上传窗口/fencing/路径约束与审计，不能删除正在执行或被引用数据。
- 扩展协调DB+私有文件备份清单、校验和与隔离目标恢复，恢复后旧lease失效；记录实际一致性点和耗时。
- 真实Supabase/本地JSON/旧schema迁移先做只读盘点、可审阅预演与备份/前向修复；旧Pynite结果元数据可保留读取但不执行旧求解。

## 前端实施

- 呈现逻辑删除/被清理/恢复后结果的真实状态，任务和数据引用不可被前端绕开。
- 提供有权限的备份/迁移状态或文档入口；不向普通浏览器暴露物理路径、存储密钥或DB凭据。

## 必须通过的验收

- 当前原生静力/所选动力结果备份→隔离目标恢复→revision/hash/依赖/块/checksum查询一致。
- 活动上传、paused或未来study引用的保守处理、撤权和跨租户清理拒绝。
- 失败恢复保留证据，成功临时数据只清理已验证属于本次测试的安全路径。

## 范围与停止条件

- R25–R29新增agent/study/图纸等域时必须增量补引用与恢复测试，不用不存在的未来服务假充已验。
- RPO/RTO、轮转/off-site策略需明确目标；未部署云环境不声称云恢复通过。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R24.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
