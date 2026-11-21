# R28：选定规范的确定性验算插件与设计结果

日期：2026-11-01。阶段：G 智能与工程业务。初始状态：NOT_STARTED。

执行条件：条件主线：选定规范、材料与合法资料后执行真实规则；不阻塞响应约束产品。

前置步骤：[R03](R03-section-material-units.md)、[R05](R05-native-frame-static-e2e.md)、[R21](R21-async-export-reports.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M02](../../../backend/prompts/M02-domain-contracts-units.md)、[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M30](../../../backend/prompts/M30-section-optimization.md)、[M32](../../../backend/prompts/M32-design-check-plugins.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M32-design-check-plugins.md](../../../backend/prompts/M32-design-check-plugins.md)
- [backend/src/fea_backend/domain](../../../backend/src/fea_backend/domain)
- [backend/src/fea_backend/postprocessing](../../../backend/src/fea_backend/postprocessing)
- [frontend/src/features/fea/shared](../../../frontend/src/features/fea/shared)

## 本步目标

在明确规范/版本/材料/规则范围后交付一个可审计的真实验算子集，供查询、报告和优化使用。

## 后端实施

- 先确认规范地区/版本、合法资料、材料体系和首批构件/规则；未给定则只做接口/能力目录/缺项，不能标完整验算完成。
- 把FEA响应与有效长度、侧向支承、组合/安全系数等设计条件分开，所有参数有来源。
- 实现确定性公式/条款版本/适用范围与逐项证据，结果包含未覆盖项；独立计划/版本与机器查询。
- 仅将已验证设计metric开放给R27/X04；基础FE求解继续全部自有。

## 前端实施

- 设计参数输入/来源、规则选择、利用率与控制工况、缺项/不适用/未覆盖显示，支持证据报告。
- 单条规则通过不能显示构件或整体全部合格；Agent解释不能覆盖确定性规则值。

## 必须通过的验收

- 选定规则独立手算/权威公开算例、边界和单位；合法引用而非复制整部规范。
- 更换规则版本或假设会新建验算结果，旧result与当前模型不误用。
- 真实API/查询/UI、优化metric映射和未知设计参数/规范不匹配拒绝。

## 范围与停止条件

- 本步骤依赖工程规范和设计输入；不足时状态保持PARTIAL/缺项，不自动选择地区规范。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R28.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
