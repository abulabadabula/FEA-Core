# R15：线性模态时程、分块与时间轴前后端闭环

日期：2026-11-01。阶段：D 动力生产化。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R08](R08-indexed-results-foundation.md)、[R11](R11-modal-production-backend.md)、[R12](R12-modal-mass-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M13](../../../backend/prompts/M13-durable-jobs.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M25](../../../backend/prompts/M25-mass-modal-analysis.md)、[M28](../../../backend/prompts/M28-modal-time-history.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/time_history.py](../../../backend/src/fea_backend/solvers/native/advanced3d/time_history.py)
- [backend/src/fea_backend/domain/inelastic3d.py](../../../backend/src/fea_backend/domain/inelastic3d.py)
- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

将已有Newmark模态时程接入正式任务和有界分块时间查询/播放。

## 后端实施

- 复用time_history.py，冻结时间函数、scale、方向、结构阻尼、初值、dt和输出采样；基底加速度与外力不混用。
- 内部积分步与输出步分开，chunk/精确极值保留原time_index/time_s和模态状态；有界写入与按时间范围/实体查询。
- 按阶段/步检查取消及时间×DOF/通道预算，临时块仅成功后通过fencing正式发布。
- 相对/绝对加速度与保留模态恢复力明确标识，不把截断模态反力当完整惯性平衡。

## 前端实施

- 提供时程输入预览、插值/外推/时间步与modal依赖设置，显示原始时间轴和单位。
- 时间切片/曲线/播放/极值定位按需加载，拖动取消旧查询；降采样播放不改变准确读数或峰值。

## 必须通过的验收

- 自由/阻尼振动、阶跃激励、初速度、独立离散相位及dt细化收敛。
- 不同output_stride保持积分轨迹和准确极值；chunk边界、非均匀输入与外推正确。
- 真实PG/child/块发布/浏览器播放及中途取消、超限、DB/文件失败无错误成功。

## 范围与停止条件

- 不把稳定积分等同足够精确；自适应步长、多支承激励和缺失质量修正未验则关闭。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R15.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
