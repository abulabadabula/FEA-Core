# R09：原生静力结果表、变形与内力/云图查看

日期：2026-11-01。阶段：C 结果基础。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R07](R07-connections-building-ui.md)、[R08](R08-indexed-results-foundation.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [frontend/AGENTS.md](../../../frontend/AGENTS.md)
- [frontend/src/features/fea2d](../../../frontend/src/features/fea2d)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)
- [backend/src/fea_backend/postprocessing](../../../backend/src/fea_backend/postprocessing)

## 本步目标

在现有2D/3D工作区形成可追溯的静力结果查看体验，而不混淆显示与精确计算。

## 后端实施

- 复用有界结果查询提供变形、杆场、壳采样、控制站点/位置和精确探针；保留源ID、局部轴、单位和质量信息。
- 明确采样极值/连续杆场控制值/壳积分点的差别，不能把平滑显示值冒充设计或全局精确极值。

## 前端实施

- 按case/field/component选择结果，变形倍率只影响显示；杆内力图、壳局部方向/上下表面和availability可检查。
- 源模型与FE网格映射、旧版本标记、图例单位、选择/探针及加载/取消状态保持一致；不跨材料默认平滑。
- 复用共享视图/面板/工具栏约定；PDF及原建模动作不回归，绘图不修改冻结结果。

## 必须通过的验收

- 真实native静力浏览器结果与SDK float64查询一致；坐标、符号、单位、变形倍率和null显示正确。
- 切换旧job/case或快速取消不会显示过期结果；无权限/被清理结果有准确状态。
- 有界加载和前端解码性能记录；截图只作视觉QA，不替代数值对照。

## 范围与停止条件

- 不在本步伪造模态/谱/时程视图；仅为已有真实结果提供查看能力。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R09.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
