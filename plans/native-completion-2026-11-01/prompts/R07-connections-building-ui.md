# R07：空间MPC、端区、有效刚度及楼层墙肢输入与结果

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R03](R03-section-material-units.md)、[R04](R04-contracts-capabilities-errors.md)、[R05](R05-native-frame-static-e2e.md)、[R06](R06-native-plane-shell-e2e.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M22](../../../backend/prompts/M22-mpc-connections.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/docs/spatial-connections.md](../../../backend/docs/spatial-connections.md)
- [backend/docs/effective-stiffness-timoshenko.md](../../../backend/docs/effective-stiffness-timoshenko.md)
- [backend/docs/building-static.md](../../../backend/docs/building-static.md)
- [backend/src/fea_backend/solvers/native/connected3d](../../../backend/src/fea_backend/solvers/native/connected3d)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

让native-connected-3d已有空间连接和建筑静力功能能由前端显式配置、冻结计算和查询。

## 后端实施

- 复用spatial_rigid_3d：Equal、XY楼盖、Body、支座兼容与一次仿射约束；不另施一次约束。
- 映射端部全局偏心/六DOF完全刚性端区、有效刚度basis、EB/Timoshenko、building stories/drift_pairs/piers。
- 独立核验楼层切面/墙肢接口与MPC作用、物理反力、梁弹性面station和控制点来源。

## 前端实施

- 在既有左侧属性/Define窗口编辑显式参考节点、节点组/DOF、端区、修正和楼层/墙肢；所有定义支持保存/往返/撤销重做。
- 展示楼层位移、层间位移角、层剪力/矩、墙肢合力/矩、支座与约束作用，并区分原节点/弹性面。
- 复杂步骤分A连接输入、B楼层墙肢结果独立验收；未完成子项不得笼统标R07完成。

## 必须通过的验收

- 偏心楼盖转动产生正确平移，Body梁墙力偶、刚性段自重/均布荷载合力合矩解析核对。
- 三层框架墙基准经实际UI→原生Worker→结果查询，含Timoshenko、有效刚度、沉降和原revision保持。
- 缺真实参考DOF、重复/矛盾/相关约束、错误墙肢/切面被定位；既有前端几何编辑引用不丢失。

## 范围与停止条件

- 完全刚性端区不等于部分刚域系数；不猜节点组、楼层、墙肢、端区长度或开裂系数。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R07.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
