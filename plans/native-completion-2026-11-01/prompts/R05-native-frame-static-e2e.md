# R05：二维和三维原生梁静力完整闭环

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M09](../../../backend/prompts/M09-native-2d-frame.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/frame3d](../../../backend/src/fea_backend/solvers/native/frame3d)
- [backend/tests/integration/db/test_native3d_production.py](../../../backend/tests/integration/db/test_native3d_production.py)
- [backend/docs/native-3d.md](../../../backend/docs/native-3d.md)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)
- [docs/LOCAL_FEA_INTEGRATION_CHECK.zh-CN.md](../../../docs/LOCAL_FEA_INTEGRATION_CHECK.zh-CN.md)

## 本步目标

将现有native-2d/native-3d梁静力能力从实际前端数据一路验证到正式结果，作为后续集成的稳定基线。

## 后端实施

- 复用现有编译/adapter/质量/Worker/发布与查询；补真实集成缺口而非另写同步求解接口。
- 验证节点力矩、均布荷载、自重、局部轴、释放、非零支座位移和适用静力组合；原DOF/原构件结果与缺失分量明确。
- 所有结果绑定revision/plan/attempt及实际实现版本，失败和机构不发布成功结果。

## 前端实施

- 用现有建模、库、保存与分析面板提交原生梁计划；展示进度、失败诊断、原版本结果及准确单位。
- 刷新/重新登录、SSE中断轮询、历史任务选择、取消与幂等重试保持一致；不修改用户现有云配置。

## 必须通过的验收

- 悬臂轴向、双向弯曲、扭转与释放/沉降等独立解析；不能以另一FE引擎数值作expected。
- 真实浏览器→API→PG→独立原生child→正式发布→SDK/HTTP/浏览器回读一致，含前端自有3D路径。
- 冻结计划后编辑模型、重复提交、撤权、取消、机构/预算失败均有证据且无错误发布。

## 范围与停止条件

- 本步只认证已有梁静力子集；复杂MPC/壳由后续步骤独立验收。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R05.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
