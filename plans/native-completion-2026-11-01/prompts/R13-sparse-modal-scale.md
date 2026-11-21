# R13：自有稀疏模态与工程规模资源验证

日期：2026-11-01。阶段：D 动力生产化。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R11](R11-modal-production-backend.md)、[R12](R12-modal-mass-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M25](../../../backend/prompts/M25-mass-modal-analysis.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/modal.py](../../../backend/src/fea_backend/solvers/native/advanced3d/modal.py)
- [backend/src/fea_backend/domain/advanced3d.py](../../../backend/src/fea_backend/domain/advanced3d.py)
- [backend/docs/native-advanced-3d.md](../../../backend/docs/native-advanced-3d.md)
- [backend/implementation-notes/M18.md](../../../backend/implementation-notes/M18.md)

## 本步目标

以实际稀疏算法和可测资源预算扩大模态范围，不直接放大当前稠密求解上限。

## 后端实施

- 评估与当前稀疏K、奇异M、MPC、无质量DOF相容的特征求解路径，形成ADR；可复用NumPy/SciPy线性代数，不接其他有限元引擎。
- 实现带容差、迭代诊断、收敛/不收敛、模态排序/重根子空间和预算预检的原生FE模态路径。
- 按实测验证新的DOF/nnz/模态数/输出范围，保留已验小规模基线与可靠失败，不增加假质量。

## 前端实施

- 展示求解规模、预计资源限制和不收敛诊断；大振型按R08有界加载，准确读数仍float64。
- 同一请求的密集/稀疏方法选择与版本写入审阅计划，不静默改算法或放宽覆盖标准。

## 必须通过的验收

- 解析杆/梁频率和网格收敛；与独立小型广义特征系统/已验原生稠密结果核对。
- 重根按子空间、特征残差/质量正交性、无质量转角、机构、迭代失败与超限测试。
- 固定结构模型实测峰值内存/时间/nnz/输出，并在真实Worker取消/资源限制下验证。

## 范围与停止条件

- 不得将小样本时延写成SLA，不因本步存在就开放任意大型模型或初应力模态。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R13.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
