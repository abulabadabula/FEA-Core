# R14：反应谱、模态依赖与统计结果前后端闭环

日期：2026-11-01。阶段：D 动力生产化。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R11](R11-modal-production-backend.md)、[R12](R12-modal-mass-ui.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M25](../../../backend/prompts/M25-mass-modal-analysis.md)、[M27](../../../backend/prompts/M27-response-spectrum.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/spectrum.py](../../../backend/src/fea_backend/solvers/native/advanced3d/spectrum.py)
- [backend/src/fea_backend/solvers/native/advanced3d/responses.py](../../../backend/src/fea_backend/solvers/native/advanced3d/responses.py)
- [backend/docs/native-advanced-3d.md](../../../backend/docs/native-advanced-3d.md)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)

## 本步目标

将已有自有SRSS/CQC谱计算接入正式任务、冻结模态依赖和可解释的前端结果。

## 后端实施

- 复用spectrum.py，冻结函数周期/伪加速度/scale_m_s2、阻尼、方向组合、覆盖和外推；拒绝重复乘g。
- 谱计划显式绑定同模型/质量/mesh/实现的modal结果；依赖等待/失败/过期、预算、取消与缓存键进入现有DAG/任务。
- 保持先形成每模态支座合力/层间差再组合的恢复顺序；统计峰值独立类型，不走静力有符号Linear Add。
- 查询/导出保留方向、方法、覆盖、无符号和非同时响应元数据；未验证规则不发布能力。

## 前端实施

- 编辑/导入谱函数与阻尼/方向/scale，选择可兼容的modal版本并审阅依赖；显示谱曲线及不合法/超范围诊断。
- 峰值表/云图明确统计峰值、分量非同时；不能把峰值合成某一时刻平衡的向量或相减节点峰值算层间位移。

## 必须通过的验收

- SDOF谱解、独立CQC相关校验、近频/重根、零阻尼、单位和覆盖阈值基准。
- 真实modal依赖→谱job→查询/浏览器/SDK；修改质量/mesh/revision后拒绝复用。
- 谱失败、缺依赖、撤权/取消和篡改不能产生静力或假成功结果。

## 范围与停止条件

- 缺失质量修正、100/30、规范谱生成、静力±谱设计包络和墙肢谱合力需另选明确子阶段，不能自动宣传支持。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R14.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
