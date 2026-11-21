# X05：形状参数、重网格与自有响应优化

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：明确形状设计变量与约束后选入。

前置步骤：[R10](R10-compatible-building-mesh.md)、[R27](R27-discrete-section-study.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M07](../../../backend/prompts/M07-validation-compilation.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M21](../../../backend/prompts/M21-analysis-meshing.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M34](../../../backend/prompts/M34-shape-topology-surrogates.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M34-shape-topology-surrogates.md](../../../backend/prompts/M34-shape-topology-surrogates.md)
- [backend/src/fea_backend/preprocessing](../../../backend/src/fea_backend/preprocessing)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

在受限几何参数和真实网格重建下进行形状优化，最终用自有内核完整复核。

## 后端实施

- 限定节点/跨度/高度/几何参数范围和制造/相交约束，参数变动产生typed proposal和新revision。
- 每次几何变化重新生成mesh/hash、局部轴、加载方向、自重/质量，不复用旧分解或不相容模态。
- 复用study预算/失败/恢复/最终复核，保护支座/荷载设计语义和引用。

## 前端实施

- 形状范围和约束预览、候选差异、mesh诊断/失败与采用流程，保留源参数/模型版本。
- 展示真实原生响应与覆盖，不用单纯渲染效果作为优化成功。

## 必须通过的验收

- 已知低维几何问题的独立参照、相交/零长度/网格退化拒绝。
- 几何改变后的总荷载/质量/约束/映射独立核对。
- 真实候选与最终原生FEA、恢复/取消/预算和ETag冲突。

## 范围与停止条件

- 先限现有可验证几何范围；不自动包含任意曲面或拓扑重构。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X05.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
