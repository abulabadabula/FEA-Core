# R20：材料非线性直接时程与真实动力结果

日期：2026-11-01。阶段：E 二阶与非线性。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R15](R15-modal-history-production-ui.md)、[R18](R18-hinges-pushover-production.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)、[M28](../../../backend/prompts/M28-modal-time-history.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py](../../../backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py)
- [backend/src/fea_backend/domain/inelastic3d.py](../../../backend/src/fea_backend/domain/inelastic3d.py)
- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

将已有直接Newmark材料非线性积分接入生产，形成有预算的状态历史、真实动力反力和前端播放。

## 后端实施

- 复用同一本构的direct_history，冻结质量、初始条件、dt、质量比例阻尼、Newton/线搜索和输出规则。
- 无质量内部DOF的初始兼容与每步平衡保留，不造小转动质量；收敛后才提交材料状态。
- 真实相对/绝对加速度、动力支座/MPC作用、铰/层状态与精确内部步极值分块发布。

## 前端实施

- 清楚区分模态线性时程与直接材料非线性时程，选择适用材料/方向/时间参数。
- 按实际时间轴查看响应和状态，显示迭代/失败步，抽样播放与精确峰值查询分开。

## 必须通过的验收

- 弹性极限动力解析、独立非线性小系统、初始加速度/无质量兼容与动力平衡。
- 不同输出采样不改轨迹/极值；失败/取消不提交试算状态或不完整正式结果。
- 真实隔离任务的CPU/内存/步数/输出上限与浏览器大于一块的时间切片回读。

## 范围与停止条件

- 含分层J2壳的直接时程另需R19通过；纯端铰模型不被迫等待壳扩展。
- 仍为固定几何材料非线性；不包含几何二阶耦合、弧长、软化倒塌判定或自动步长。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R20.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
