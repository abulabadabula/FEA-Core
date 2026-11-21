# X06：二维SIMP拓扑、灵敏度与重构复核

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：明确二维设计域/目标后选入。

前置步骤：[R06](R06-native-plane-shell-e2e.md)、[R10](R10-compatible-building-mesh.md)、[R27](R27-discrete-section-study.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M20](../../../backend/prompts/M20-plane-continuum-elements.md)、[M21](../../../backend/prompts/M21-analysis-meshing.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M34](../../../backend/prompts/M34-shape-topology-surrogates.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M34-shape-topology-surrogates.md](../../../backend/prompts/M34-shape-topology-surrogates.md)
- [backend/src/fea_backend/solvers/native/plane.py](../../../backend/src/fea_backend/solvers/native/plane.py)
- [backend/src/fea_backend/solvers/native/plane_elements.py](../../../backend/src/fea_backend/solvers/native/plane_elements.py)

## 本步目标

从一个二维线弹性compliance/体积约束问题实现真正的自有拓扑优化，而非密度图演示。

## 后端实施

- 冻结设计/非设计域、荷载/支座保护、密度插值、过滤/最小尺度和优化更新方法，按已验二维单元组装。
- 实现并独立校验目标/约束灵敏度、迭代收敛、网格依赖和预算；若有E_min，必须是明确插值模型参数而非失败后的补刚度。
- 保存密度场/参数/seed/版本，阈值与几何重构后重新网格并执行完整原生FEA，才能形成可采用候选。

## 前端实施

- 设计域/非设计域和边界输入、密度迭代/预算、阈值重构预览及复核结果。
- 密度图不显示为已通过构造/规范设计的实体构件，未复核状态清楚可见。

## 必须通过的验收

- 小型解析/公认基准与独立差分灵敏度、体积约束/过滤/最小尺度检查。
- 网格细化与变化、断裂/机构/重构失败拒绝，荷载支座不会被优化删除。
- 自有原生最终复核、引用/预算/暂停恢复、跨项目权限。

## 范围与停止条件

- 不承诺三维任意拓扑、可制造性全覆盖或规范合格；无核心算法不以框架占位记完成。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X06.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
