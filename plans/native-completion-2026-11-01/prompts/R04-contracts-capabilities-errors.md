# R04：契约同步、能力驱动计划与可定位错误

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R02](R02-native-only-validation.md)、[R03](R03-section-material-units.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M07](../../../backend/prompts/M07-validation-compilation.md)、[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/scripts/export_contracts.py](../../../backend/scripts/export_contracts.py)
- [backend/scripts/export_web_types.py](../../../backend/scripts/export_web_types.py)
- [backend/src/fea_backend/api](../../../backend/src/fea_backend/api)
- [backend/src/fea_backend/application/analysis_plans](../../../backend/src/fea_backend/application/analysis_plans)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)
- [frontend/src/features/fea/shared/useFEAAnalysis.ts](../../../frontend/src/features/fea/shared/useFEAAnalysis.ts)

## 本步目标

让前端依据实际模型及部署能力构造合法原生计划，并把具体校验问题交给用户处理。

## 后端实施

- 导出真实domain/OpenAPI/JSON Schema并同步TS；保留旧静力payload和旧结果可读性。
- 明确capability与compiler shell/constraint policy、formulation、输出字段的关系；整模型匹配，不由一个局部profile承诺可求解。
- 将缺参/对象/字段/unsupported/预算/不稳定错误保持稳定code、pointer、entity和trace，权限由服务器注入。
- 新原生profile排除Pynite选择和fallback，历史接口/结果结构保留，旧计划不自动换引擎。

## 前端实施

- 重构既有review请求构造：按纯梁、纯plane、shell和混合模型选择合法字段与显式policy，不再固定发送全部member/rotation字段。
- 展示后端issues并定位左侧对应对象；允许用户修正后重建计划，完整展示冻结版本、引擎、参数和预算。
- 不会把保存成功或渲染成功显示为分析就绪；未验功能在提交前说明具体限制。

## 必须通过的验收

- 纯Area不再索取不存在的梁字段；壳/MPC有明确policy；不支持组合被定位而不是丢对象。
- 契约无漂移，前端旧工程可读取，跨项目/撤权仍拒绝。
- 计划审阅后修改模型必须重新保存/审阅；explicit native引擎不可用不能fallback到vendor。

## 范围与停止条件

- 不先写所有新分析空schema/假capability；本步以现有静力请求真实可用为验收。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R04.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
