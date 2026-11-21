# R18：双线性端铰、循环静力与推覆生产接线

日期：2026-11-01。阶段：E 二阶与非线性。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R07](R07-connections-building-ui.md)、[R08](R08-indexed-results-foundation.md)、[R16](R16-pdelta-production-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/materials.py](../../../backend/src/fea_backend/solvers/native/advanced3d/materials.py)
- [backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py](../../../backend/src/fea_backend/solvers/native/advanced3d/nonlinear.py)
- [backend/src/fea_backend/solvers/native/advanced3d/inelastic_api.py](../../../backend/src/fea_backend/solvers/native/advanced3d/inelastic_api.py)
- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)

## 本步目标

将已有材料非线性串联端铰和推覆从本地数值接口接为明确受限的正式分析。

## 后端实施

- 复用materials/非线性求解，冻结铰位置、k/My/b、加载/位移控制、重力预加载、收敛与状态参数。
- 状态试算/提交分离，各组合独立；弹性梁与串联铰柔度真实累计，不等同无限刚度自动屈服截面。
- 发布控制位移—基底剪力、荷载因子、节点/支座/MPC及铰状态和诊断，原子成功后可查询。

## 前端实施

- 在既有构件/分析流程编辑明确RY/RZ端铰、预加载及控制DOF，显示路径/滞回和铰状态。
- 结果页提示材料非线性固定几何范围；工程材料数值需要来源，不从截面几何猜My。

## 必须通过的验收

- 梁+串联弹性铰独立柔度、屈服/理想塑性平台、卸载反向与闭合滞回功。
- 位移控制/重力预加载、状态隔离、线搜索失败不提交试算状态。
- 真实生产任务/浏览器曲线与SDK精确回读，取消/超限/撤权无错误发布。

## 范围与停止条件

- 不含轴力—双弯矩相互作用、扭转铰、RC损伤或P-Delta耦合；X02/X03另验。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R18.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
