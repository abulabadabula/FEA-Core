# X02：自有几何二阶与材料非线性真正耦合

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：产品明确要求材料与几何效应共同作用时选入。

前置步骤：[R16](R16-pdelta-production-ui.md)、[R18](R18-hinges-pushover-production.md)、[R23](R23-native-reliability-release-tests.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)、[M28](../../../backend/prompts/M28-modal-time-history.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/pdelta.py](../../../backend/src/fea_backend/solvers/native/advanced3d/pdelta.py)
- [backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py](../../../backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py)
- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)

## 本步目标

选择明确的梁柱/端铰子集，实现统一残差、切线与收敛状态的几何—材料耦合。

## 后端实施

- 先写运动学/应力度量、几何刚度/材料切线、释放/端区/MPC和载荷路径ADR，区分小转角二阶与共回转大变形。
- 统一装配/迭代与状态提交，不叠加P-Delta结果和独立塑性结果；逐组合独立，重力预加载保持几何初应力。
- 声明稳定性/路径/控制方式与质量策略，失败仅诊断；若扩展到壳/J2或直接时程，分别要求R19/R20后另验。

## 前端实施

- 显式选择耦合分析及可用材料/几何范围，展示荷载路径、收敛与失稳状态。
- 前端不能把两份已算结果组合成“耦合”结果；准确标识版本与控制参数。

## 必须通过的验收

- 弹性二阶极限、固定几何塑性极限和独立非线性小系统，切线差分/步长细化。
- 重力预载后侧推、释放/MPC、卸载/失败状态回滚及不收敛拒绝。
- 实际原生隔离任务与查询/UI，预算和取消仍生效。

## 范围与停止条件

- 本步不自动包括弧长、软化、断裂、接触和倒塌判定；每项另需明确数学及验证。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X02.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
