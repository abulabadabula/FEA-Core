# R11：质量与模态的正式计划、原生Worker和结果服务

日期：2026-11-01。阶段：D 动力生产化。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)、[R07](R07-connections-building-ui.md)、[R08](R08-indexed-results-foundation.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M07](../../../backend/prompts/M07-validation-compilation.md)、[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M25](../../../backend/prompts/M25-mass-modal-analysis.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/domain/advanced3d.py](../../../backend/src/fea_backend/domain/advanced3d.py)
- [backend/src/fea_backend/solvers/native/advanced3d/api.py](../../../backend/src/fea_backend/solvers/native/advanced3d/api.py)
- [backend/src/fea_backend/solvers/native/advanced3d/mass.py](../../../backend/src/fea_backend/solvers/native/advanced3d/mass.py)
- [backend/src/fea_backend/solvers/native/advanced3d/modal.py](../../../backend/src/fea_backend/solvers/native/advanced3d/modal.py)
- [backend/docs/native-advanced-3d.md](../../../backend/docs/native-advanced-3d.md)
- [backend/docs/adr/0016-native-advanced-local-kernels.md](../../../backend/docs/adr/0016-native-advanced-local-kernels.md)

## 本步目标

复用已经验证的advanced3d质量/模态内核，交付第一个真实动力后端闭环。

## 后端实施

- 为质量定义/模态参数建立明确的canonical工况或计划绑定映射，冻结source revision、mesh、质量贡献、MPC、求解与实现版本；不只在kind枚举加字符串。
- 扩展现有plan/adapter/child/raw/独立质量/原子发布，保留静力兼容；注册一条真实通过启动验证的原生modal规则。
- 处理集中质量、刚性端区惯量和T对K/M同变换；无质量DOF、机构、重根、归一化和参与质量语义沿已验内核保留。
- 提供有界modal summary、mode_id、频率、参与/有效质量与振型查询和SDK；模态形状不能当作静力位移ResultBundle。

## 前端实施

- 同步类型和SDK/API客户端，提供最小可审阅质量/模态请求及结果表入口，完整交互在R12扩展。
- 显示所选质量源、模态数、适用DOF预算和未支持项，不靠把动力定义删除后进行静力求解。

## 必须通过的验收

- SDOF/悬臂尖端质量、刚性楼盖偏心惯量、梁壳质量积分与独立小系统特征解。
- 实际PG→冻结modal plan→原生隔离child→独立质量→正式查询；取消/超限/撤权/篡改不得发布。
- 模态残差、正交性、完整重根组与质量覆盖报告正确；旧静力计划/结果回归通过。

## 范围与停止条件

- 先保持现有600默认/1200最高的稠密范围，R13另验稀疏规模；不补小质量或弱弹簧。
- 输出频率/振型/质量而非伪造工程实际位移；不把本地CLI回放当作生产Worker验收。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R11.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
