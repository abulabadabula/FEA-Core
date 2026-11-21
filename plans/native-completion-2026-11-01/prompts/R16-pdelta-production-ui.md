# R16：自有空间EB二阶静力正式服务与前端

日期：2026-11-01。阶段：E 二阶与非线性。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)、[R07](R07-connections-building-ui.md)、[R08](R08-indexed-results-foundation.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/pdelta.py](../../../backend/src/fea_backend/solvers/native/advanced3d/pdelta.py)
- [backend/docs/native-advanced-3d.md](../../../backend/docs/native-advanced-3d.md)
- [backend/src/fea_backend/domain/advanced3d.py](../../../backend/src/fea_backend/domain/advanced3d.py)

## 本步目标

将已有EB初应力迭代作为独立分析类型接入生产，并准确处理收敛、失稳与组合。

## 后端实施

- 复用pdelta.py，冻结荷载步/迭代与双收敛标准；每个组合从独立初态求解，不相加二阶结果。
- 保持Ke+Kg及荷载的端释放凝聚、MPC/端区运动学一次施加，输出原模型及实际广义作用/诊断历史。
- 独立质量与能力规则限定EB框架；失败/不收敛仅诊断，正式任务不降级为线性或自动改变参数。

## 前端实施

- 提供明确“EB初应力二阶”分析选择、参数/组合审阅、迭代历史与失稳诊断。
- 对含壳/Timoshenko或其他未支持对象给出定位原因，保留原模型，不删除单元以求解。

## 必须通过的验收

- 常轴力梁柱独立解析解、网格细化、拉压符号、释放凝聚与独立组合基准。
- 真实API/Worker/查询/浏览器；不收敛、失稳、超限/取消/篡改不能发布成功。
- 与原生线性极限及独立小系统核对，不运行任何第三方FE对照。

## 范围与停止条件

- 本步不是壳几何刚度、Timoshenko二阶、塑性与几何耦合或大转动；这些需X02或独立扩展。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R16.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
