# X01：自有倾斜平面壳与复杂几何的选定扩展

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：明确需要倾斜壳或新壳几何时选入。

前置步骤：[R06](R06-native-plane-shell-e2e.md)、[R07](R07-connections-building-ui.md)、[R10](R10-compatible-building-mesh.md)、[R23](R23-native-reliability-release-tests.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M07](../../../backend/prompts/M07-validation-compilation.md)、[M21](../../../backend/prompts/M21-analysis-meshing.md)、[M22](../../../backend/prompts/M22-mpc-connections.md)、[M23](../../../backend/prompts/M23-shell-elements.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/shell](../../../backend/src/fea_backend/solvers/native/shell)
- [backend/src/fea_backend/postprocessing](../../../backend/src/fea_backend/postprocessing)
- [backend/docs/native-planar-surfaces.md](../../../backend/docs/native-planar-surfaces.md)
- [frontend/AGENTS.md](../../../frontend/AGENTS.md)

## 本步目标

在需要非Cartesian板墙时，先扩展一个可验证的倾斜平面壳子集，不一次承诺曲壳/所有单元。

## 后端实施

- 形成formulation/局部物理DOF/法向/旋转协变、装配与连接ADR，原Cartesian行为和默认值不变。
- 自有实现倾斜平面单元变换、一致荷载、恢复与独立质量；不以钻转罚刚度绕过物理DOF子空间。
- 兼容网格/source映射、梁壳连接和capability逐项验证；三角弯曲、曲壳、翘曲另列未支持或独立后续子阶段。

## 前端实施

- 几何/法向/局部轴和适用behavior诊断、输入/预览/结果查看按所选新子集扩展。
- 不把任意渲染面直接变成可算壳；原实体/网格和编辑引用保留。

## 必须通过的验收

- 刚体运动零应变、旋转前后能量/荷载/位移协变、膜patch及板弯曲/网格收敛。
- 法向翻转/top-bottom、倾斜梁壳传力与合力合矩独立核对。
- 真实原生Worker及浏览器闭环，退化/翘曲/不匹配对象明确拒绝。

## 范围与停止条件

- 必须先锁定一种几何/formulation及其验收；只建立接口不等于新单元交付。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X01.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
