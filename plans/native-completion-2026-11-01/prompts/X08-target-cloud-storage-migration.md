# X08：目标云存储、部署与真实迁移验收

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：需要云发布且目标环境/账号与授权明确后选入。

前置步骤：[R21](R21-async-export-reports.md)、[R22](R22-native-install-runtime.md)、[R23](R23-native-reliability-release-tests.md)、[R24](R24-lifecycle-backup-recovery.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M05](../../../backend/prompts/M05-identity-authorization.md)、[M12](../../../backend/prompts/M12-artifact-storage.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M17](../../../backend/prompts/M17-local-cloud-deployment.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/deploy](../../../backend/deploy)
- [backend/docs/runtime.md](../../../backend/docs/runtime.md)
- [backend/docs/artifacts.md](../../../backend/docs/artifacts.md)
- [backend/implementation-notes/M36.md](../../../backend/implementation-notes/M36.md)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)

## 本步目标

在目标平台和授权账号明确后，验证同一原生服务的云端API/Worker、私有存储和恢复迁移。

## 后端实施

- 先明确账号/区域/网络/存储/身份与资源、RPO/RTO及成本边界，准备具体部署/回滚/数据迁移预演。
- 实际验证TLS/代理/SSE、OIDC、API与Worker分离、最小权限、私有对象、匿名拒绝、expiry/撤销与完整性。
- 按目标服务完成备份→隔离目标恢复及数据校验；本地模拟或模板存在不算目标云已验。
- 所有FEA仍仅用自有引擎；旧Pynite接口代码可随包保留但不安装/启动vendor求解。

## 前端实施

- 前端使用公开API origin/profile配置，认证/任务恢复/流或轮询/私有下载在真实目标环境闭环。
- 个人旧项目迁移按预演差异审阅，前端项目/版本身份与新后端映射明确。

## 必须通过的验收

- 两租户多项目在目标API/存储上的越权/撤权/失效链接与跨环境限制。
- 真实原生job、取消/崩溃/重启、代理断流和下载范围，绑定部署版本。
- 目标恢复的revision/plan/result/chunk/checksum一致，记录实际恢复耗时与未验范围。

## 范围与停止条件

- 凭据/资源/部署授权不足时保留可审阅方案和缺项，不擅自创建收费资源或进行真实不可逆切换。
- 目标云未选不阻塞明确的本地Windows子集发布；不能据此标完整云Gate通过。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X08.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
