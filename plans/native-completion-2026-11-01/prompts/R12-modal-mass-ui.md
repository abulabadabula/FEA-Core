# R12：质量源、模态设置与振型结果前端闭环

日期：2026-11-01。阶段：D 动力生产化。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R09](R09-static-result-viewer.md)、[R11](R11-modal-production-backend.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M25](../../../backend/prompts/M25-mass-modal-analysis.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/docs/native-advanced-3d.md](../../../backend/docs/native-advanced-3d.md)
- [backend/src/fea_backend/domain/advanced3d.py](../../../backend/src/fea_backend/domain/advanced3d.py)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)

## 本步目标

让用户可明确配置质量来源、审阅模态计划并查看真实振型及质量参与结果。

## 后端实施

- 补全密度/节点/荷载投影质量的输入检查、贡献追溯及重复自重拒绝；结果区分表示质量、可激发质量和已取模态质量。
- 冻结modal结果引用与参数，供谱/时程选择；不同revision/质量/mesh/实现不允许复用。

## 前端实施

- 在现有Define/分析流程编辑质量源、方向投影/g、模态数、归一化和覆盖阈值；输入单位和来源可读。
- 显示频率/周期/有效质量、mode选择与振型动画；倍率/播放是显示量，不把归一化振型说成实际位移。
- 保存/重开/刷新/历史版本、加载/取消、capability变化与参数缺失的交互完整。

## 必须通过的验收

- 浏览器设置质量→审阅→原生modal job→mode与质量表/动画→SDK精确回读全链路。
- 密度质量+自重重复、反向质量投影、缺参数、机构/无可激发质量、模态截断和重根边界均定位。
- 梁、墙壳、MPC/刚性端区各有独立频率/惯量基准；客户端不拼接不同modal版本。

## 范围与停止条件

- 不自动推断项目质量源或g；非零支座、自由刚体等未验场景保持明确拒绝。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R12.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
