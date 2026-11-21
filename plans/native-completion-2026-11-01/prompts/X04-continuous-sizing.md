# X04：连续截面尺寸优化与完整原生复核

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：离散选型完成且确需连续尺寸时选入。

前置步骤：[R03](R03-section-material-units.md)、[R27](R27-discrete-section-study.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M32](../../../backend/prompts/M32-design-check-plugins.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M30-section-optimization.md](../../../backend/prompts/M30-section-optimization.md)
- [backend/src/fea_backend/application](../../../backend/src/fea_backend/application)
- [backend/docs/effective-stiffness-timoshenko.md](../../../backend/docs/effective-stiffness-timoshenko.md)

## 本步目标

在离散study基础上增加一种明确的连续尺寸方法，保持物理属性、预算与最终复核一致。

## 后端实施

- 选择受限参数化截面和变量范围，几何→A/I/J/Ay/Az来源由已验截面服务生成，不允许独立修改不相容截面属性。
- 实现一种优化算法及真实原生响应评价；适用时灵敏度与独立差分核对，失败候选不记零响应。
- 截面变化重新计算自重/质量和所有冻结工况，缓存/预算/暂停恢复与最终完整复核沿R27。

## 前端实施

- 变量上下限/目标/响应约束、收敛和基线/候选对比，采纳仍为新revision。
- 规范约束仅在R28对应规则已验时开放，未提供时标响应约束优化。

## 必须通过的验收

- 简单截面尺寸问题的解析/密集枚举参照、梯度/边界/缩放与失败处理。
- 预算涵盖最终复核；恢复前后相同状态/seed/已评估候选可追溯。
- 真实原生候选任务与最终全工况结果，质量/自重未沿用旧尺寸。

## 范围与停止条件

- 不承诺全局最优，不把截面参数化超范围的候选强行投影成“可行”。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X04.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
