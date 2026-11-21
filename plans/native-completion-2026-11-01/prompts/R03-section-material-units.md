# R03：材料截面、可靠J与剪切参数的前后端输入

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R02](R02-native-only-validation.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M07](../../../backend/prompts/M07-validation-compilation.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/domain/models.py](../../../backend/src/fea_backend/domain/models.py)
- [backend/src/fea_backend/preprocessing/importers](../../../backend/src/fea_backend/preprocessing/importers)
- [backend/docs/effective-stiffness-timoshenko.md](../../../backend/docs/effective-stiffness-timoshenko.md)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)
- [frontend/AGENTS.md](../../../frontend/AGENTS.md)

## 本步目标

让前端可完整表达当前自有梁壳所需的材料、截面、单位及来源，解决非圆截面缺J等实际阻塞。

## 后端实施

- 核对importer与canonical截面：E/nu/密度、A/Iy/Iz/J、Ay/Az、shear_area_basis、截面主轴和来源；保持旧模型兼容。
- J可来自显式可信输入或明确支持形状的独立验证计算器，保留方法/版本/单位；未知形状不得用Iy+Iz替代。
- Ay/Az表示已含修正的有效面积，缺参数定位拒绝，不从5/6或相邻截面猜值；EB与Timoshenko显式分开。
- 导入/导出、library快照、hash和schema同步；刚度修正不改变真实几何、密度、自重或质量。

## 前端实施

- 在既有材料/截面库与左侧实体检查面板补J/来源、Ay/Az/basis、密度及formulation相关输入，遵守共享Properties约定。
- 显示输入单位和不足项，新增字段进入保存/导入导出/undo-redo；旧几何模型可打开编辑。

## 必须通过的验收

- MPa、kN/m²、mm²/mm⁴到SI独立验证，保存往返不丢字段。
- 矩形或已选形状J的解析/独立基准，以及缺J、非有限值、非法Ay/Az、basis缺失的定位测试。
- 实际浏览器编辑非圆截面后保存、原生求解并回读，EB/短深Timoshenko各一组独立柔度核对。

## 范围与停止条件

- 只覆盖声明支持的截面方法；翘曲、剪心偏移与一般非对称耦合不自动开放。
- 合成测试参数不能成为用户项目默认工程事实。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R03.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
