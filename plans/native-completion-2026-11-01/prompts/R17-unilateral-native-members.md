# R17：自有受拉或受压单向构件及状态迭代

日期：2026-11-01。阶段：E 二阶与非线性。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R16](R16-pdelta-production-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M07](../../../backend/prompts/M07-validation-compilation.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M26-second-order-unilateral.md](../../../backend/prompts/M26-second-order-unilateral.md)
- [backend/src/fea_backend/solvers/native/advanced3d](../../../backend/src/fea_backend/solvers/native/advanced3d)
- [backend/src/fea_backend/domain/models.py](../../../backend/src/fea_backend/domain/models.py)

## 本步目标

补齐原M26单向构件子项，直接在自有内核实现可追溯的激活/失活与收敛。

## 后端实施

- 先选择受限轴向杆模型，定义受拉/受压、初始状态、容差、构件荷载/质量处理和与二阶组合的适用范围并写ADR。
- 自有装配/活动集或已论证状态迭代，恢复每步状态/内力；不能用弱弹簧、丢全局DOF或不明截断掩盖失稳。
- 逐组合独立状态和预算/循环/不收敛诊断，通过统一原生adapter发布准确能力。

## 前端实施

- 显式设置单向属性和分析参数，显示状态切换、失败原因及对应构件；结果冻结状态可回查。
- 保护原截面/荷载与undo-redo，不把渲染隐藏构件当作失活算法。

## 必须通过的验收

- 单杆、双杆交替受力和独立小型分段解析解；拉/压反向与状态切换。
- 全失活机构、切换循环、不收敛、构件自重/荷载处理和多组合状态隔离。
- 实际原生Worker/浏览器闭环和原系统适用平衡、取消/超限拒绝。

## 范围与停止条件

- 先交付明确轴向单向模型，不能自动宣称接触、索大变形或任意梁壳单向材料。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R17.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
