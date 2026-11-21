# R27：离散截面优化、原生候选任务与前端study

日期：2026-11-01。阶段：G 智能与工程业务。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R03](R03-section-material-units.md)、[R05](R05-native-frame-static-e2e.md)、[R07](R07-connections-building-ui.md)、[R21](R21-async-export-reports.md)、[R24](R24-lifecycle-backup-recovery.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M30-section-optimization.md](../../../backend/prompts/M30-section-optimization.md)
- [backend/implementation-notes/M19.md](../../../backend/implementation-notes/M19.md)
- [backend/src/fea_backend/application](../../../backend/src/fea_backend/application)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

先实现可独立于AI使用的小型离散截面选型，候选和最终复核都调用正式自有求解任务。

## 后端实施

- 冻结baseline、可改构件组/截面目录、目标/响应限值/成本来源/版本与预算；protected材料/荷载/支座不隐式修改。
- 候选通过M19产生revision，按hash去重并用同一原生队列预留/结算失败重试与最终复核预算。
- 持久study状态、候选/缓存/RNG或枚举进度、暂停/取消/恢复和保留引用；失败/NaN不能成为零响应可行解。
- 最佳候选重新执行全部选定工况、自重及适用质量，采用候选需要新revision/ETag；输出覆盖、控制约束与裕度。

## 前端实施

- study编辑/范围与目录审阅、预算/进度/失败候选、基线对比/候选采纳和恢复入口。
- 没有R28规范插件时明确显示“响应约束优化”，不得显示规范设计合格。

## 必须通过的验收

- 可穷举小目录的独立最优结果与完整搜索覆盖、去重、预算原子性。
- 真实原生候选job/结果、失败/取消/恢复、跨租户拒绝与最终复核预算保留。
- 采纳旧baseline/ETag冲突不覆盖当前模型，study引用不被GC误清理。

## 范围与停止条件

- 工程限值/成本/目录未知时仅允许明确的合成演示；不猜项目设计条件，不承诺启发式全局最优。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R27.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
