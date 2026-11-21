# R01：当前能力基线、原生引擎政策与状态校准

日期：2026-11-01。阶段：A 基线。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：无；从本步开始。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M00](../../../backend/prompts/M00-inventory-decisions.md)、[M01](../../../backend/prompts/M01-project-foundation.md)、[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M04](../../../backend/prompts/M04-database-repositories.md)、[M05](../../../backend/prompts/M05-identity-authorization.md)、[M06](../../../backend/prompts/M06-projects-model-revisions.md)、[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M10](../../../backend/prompts/M10-pynite-3d-frame.md)、[M22](../../../backend/prompts/M22-mpc-connections.md)、[M23](../../../backend/prompts/M23-shell-elements.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/implementation-status.md](../../../backend/implementation-status.md)
- [backend/ModulePrompts.md](../../../backend/ModulePrompts.md)
- [backend/src/fea_backend/solvers/registry.py](../../../backend/src/fea_backend/solvers/registry.py)
- [backend/docs/BACKEND_REMAINING_WORK_2026-11-01.zh-CN.md](../../../backend/docs/BACKEND_REMAINING_WORK_2026-11-01.zh-CN.md)
- [docs/LOCAL_FEA_INTEGRATION_CHECK.zh-CN.md](../../../docs/LOCAL_FEA_INTEGRATION_CHECK.zh-CN.md)

## 本步目标

把当前代码、前后端入口与可核验回执整理成唯一的当前能力矩阵，建立后续步骤的边界。

## 后端实施

- 逐项盘点native-2d、native-plane-2d、二维MPC、native-3d、native-shell-3d、native-connected-3d与advanced3d；区分数值实现、注册、HTTP/Worker、查询、前端、平台验收。
- 修正当前状态行中空间MPC关闭、自有3D延期、Timoshenko仅底层刚度等过时表述，保留注明日期的历史证据。不得把本轮盘点记成实现已完成。
- 固定当前源码/依赖/迁移/示例及Pynite接口目录只读摘要；新开发、运行profile和验收名单仅列已验证的自有引擎，M31排除。
- 记录advanced/inelastic已有本地实现和真实限制；梳理旧静力计划/历史结果兼容策略，不执行或迁移Pynite旧计划。

## 前端实施

- 盘点Save & Analyze、定义面板、材料/截面、结果字段、TS契约与真正可提交的分析类型；列出后端已有但UI尚缺的输入。
- 保留现有布局和操作路径，本步仅建立缺口与验收清单，不新增未经验证的功能按钮。

## 必须通过的验收

- 矩阵中每个“生产可用”项均指向实际注册规则、契约、真实Worker或浏览器证据；历史测试注明源码和范围。
- 核对生成schema与前端类型差异；区分未实现、未接入、未验证三种缺口。
- 记录Pynite接口只读摘要；确认盘点过程未加载/初始化任何第三方有限元引擎。

## 范围与停止条件

- 本步不重写已完成的静力算法，不以文件存在或历史绿色数量判定当前功能完成。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R01.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
