# R10：二维与三维板墙兼容网格及显式开洞子集

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)、[R06](R06-native-plane-shell-e2e.md)、[R07](R07-connections-building-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M07](../../../backend/prompts/M07-validation-compilation.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M20](../../../backend/prompts/M20-plane-continuum-elements.md)、[M21](../../../backend/prompts/M21-analysis-meshing.md)、[M22](../../../backend/prompts/M22-mpc-connections.md)、[M23](../../../backend/prompts/M23-shell-elements.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/preprocessing](../../../backend/src/fea_backend/preprocessing)
- [backend/docs/native-planar-surfaces.md](../../../backend/docs/native-planar-surfaces.md)
- [backend/implementation-notes/M21.md](../../../backend/implementation-notes/M21.md)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)

## 本步目标

扩展当前简单网格到一个明确的板墙工程子集，保证公共边/梁墙拓扑和对象映射真实兼容。

## 后端实施

- 复用既有显式/structured网格、冻结artifact和source/FE/render映射；先交付Cartesian板墙公共边、边界梁、分段和荷载不连续位置兼容。
- 第二子阶段选择明确的矩形域/矩形洞口等受限几何，实施确定性网格、质量/预算及开洞后荷载/支座引用校验。
- 网格参数/容差/版本进入hash，不静默合并不同ID，不将渲染三角化作FE网格；保留原构件荷载/截面/释放和墙肢引用。

## 前端实施

- 在既有模型操作中设置网格参数，预览FE网格与质量诊断，显式审阅生成/分段提案后提交冻结输入。
- 洞口、边界条件及原对象回查保持编辑历史一致；未知任意CAD或倾斜面不能显示为已支持。

## 必须通过的验收

- 相邻面/梁墙公共边无悬挂节点，开洞后的总面积/荷载合力合矩及支座范围独立核对。
- patch/网格细化与原生Worker冻结mesh重放通过，原模型引用和结果映射可回查。
- 交叉/退化/不匹配/洞口外或边界冲突、超预算明确拒绝；seed/版本/hash可复现。

## 范围与停止条件

- 先A匹配板墙、再B选定洞口，每个子阶段独立证据；任意CAD、曲面、非匹配tie不包含在本步承诺内。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R10.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
