# X07：代理辅助筛选与真实原生最终验收

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：已有足量授权候选数据且确有收益时选入。

前置步骤：[R23](R23-native-reliability-release-tests.md)、[R27](R27-discrete-section-study.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M34](../../../backend/prompts/M34-shape-topology-surrogates.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M34-shape-topology-surrogates.md](../../../backend/prompts/M34-shape-topology-surrogates.md)
- [backend/prompts/M30-section-optimization.md](../../../backend/prompts/M30-section-optimization.md)
- [backend/src/fea_backend/application](../../../backend/src/fea_backend/application)

## 本步目标

使用有权限的真实候选数据辅助筛选，保留真实自有FEA作为最终可行性与目标验收来源。

## 后端实施

- 冻结数据来源/权限、训练域、划分/版本/seed/误差与不确定度，防止结果或用户模型跨域泄露。
- 代理仅用于筛选/建议，域外/高不确定候选回到真实原生求解；缓存键含模型/质量/mesh/分析/规则版本。
- 输出误差和预算收益，最佳候选完整原生复核，训练/缓存记录纳入保留和删除策略。

## 前端实施

- 代理预测与真实计算结果明确区分，显示训练范围/不确定度和最终复核状态。
- 不开启代理时study仍可运行，不把预测结果写进正式FEA结果表。

## 必须通过的验收

- 固定数据独立留出误差、域外检测/不确定度、数据隔离和可复现划分。
- 代理建议失准/失败不会被误记真实可行，最终约束来自完整原生job。
- 预算/恢复/缓存失效与用户数据删除/引用处理。

## 范围与停止条件

- 不承诺启发式全局最优，不用代理代替工程规范或最终有限元验收。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X07.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
