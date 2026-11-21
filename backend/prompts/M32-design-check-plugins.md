# M32：规范验算插件与设计指标——代码生成提示词

阶段：P4专题；相对工作量：XL（不是工期承诺）。

前置模块：[M02](M02-domain-contracts-units.md)、[M03](M03-frontend-importers-sections.md)、[M11](M11-postprocessing-quality.md)、[M15](M15-rest-events-results.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

建立规范设计验算插件体系，并仅对已经明确的规范、版本、材料和规则实施真实验算。

## 代码归属

design_checks/、domain/design/、application/design_checks/、api/design_routes/、tests/numerical/design_checks/。

## 接口与数据责任

DesignCheckRequest(code,edition,material_system,scope,assumptions,result_refs)、RuleResult(inputs,rule_reference,demand,capacity,utilization,governing_case,status)；支持 NOT_CHECKED/NOT_APPLICABLE/INSUFFICIENT_INPUT。

## 实施步骤

1. 先读取已确认的地区/规范版本/材料体系及合法可用资料；如果未提供，先做插件协议、能力目录、缺输入诊断和测试专用规则，明确仍缺真实规范验收，不能猜一个默认规范上线。
2. 将 FEA 响应与构件设计参数分开：有效长度、侧向支撑、组合、安全系数、截面等级/连接等需要明确来源，不能从梁几何自动推断所有设计条件。
3. 为选定的一小类规则实现确定性计算和输入/公式/条款版本追溯；规范内容有版权时只保留必要引用和实现说明，不复制全文。
4. 正确定义结果组合/控制工况及适用范围，某规则通过不等于构件/整体全部合格；汇总完整性和未覆盖项。
5. 把已验证 metric 暴露给 M30 优化并固定规则版本；更换规范或假设会新建计划/验算结果。
6. 报告/API 输出可机器查询的证据与工程值；Agent 仅解释，不能覆盖规则结果。

## 必须通过的验收

- 选定规则使用官方算例或有来源的独立手算双重核查；边界条件/单位/失效模式覆盖。
- 缺有效长度/材料强度/支撑条件返回不足输入，不把未知参数设为最有利值。
- 单规则 passed 不成为整体 compliant；未实现规范不出现在生产可用能力中。
- 优化不得通过改变规则/系数降低目标，所有数据版本可追溯。

## 范围边界

在未确定规范的情况下不生成假合规算法；不把应力小于屈服或单项位移当完整规范设计。

## 交付与下一模块

插件 SDK、具体已实现规则及独立证据、未覆盖范围、所需工程输入清单。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

