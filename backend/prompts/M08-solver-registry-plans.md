# M08：求解器注册、能力与分析计划——代码生成提示词

阶段：P1；相对工作量：M（不是工期承诺）。

前置模块：[M02](./M02-domain-contracts-units.md)、[M07](./M07-validation-compilation.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。实现可解释、可冻结的求解器注册与计划服务，不依赖任何特定引擎的公共私有类型。

## 代码归属

solvers/base.py、solvers/registry.py、application/analysis_plans/、domain/capabilities/、tests/contracts/solvers/。

## 接口与数据责任

SolverAdapter.capabilities/validate/prepare/solve/normalize_results；AnalysisPlan 包含 revision、mesh/settings、case DAG、engine/adapter/postprocessor version、预算与输出请求。

## 实施步骤

1. 复用 M02 的 adapter/能力契约，建立受配置允许的 registry。只有真实安装、初始化且通过相应验证的能力可对外开放。
2. 从模型和请求收集元素、材料、约束、荷载、分析、质量和输出需求；能力匹配按组合进行，不把多个独立支持点拼成任意混合支持。
3. 实现 explicit/auto 选择：explicit 精确匹配，auto 返回候选排除与选择理由；冻结解析后的版本和 settings。执行时不可用不得静默换引擎。
4. 建立工况 DAG、线性组合可用性、请求预算与租户上限取严格值；资源估计给区间/未知，不将 DOF 阈值包装成性能保证。
5. 生成稳定 plan hash，包含模型、网格、全部执行参数和版本；保存与鉴权由现有 repository 或 M13/M15 wiring 集成，不为 planner 另造内存生产存储。
6. 测试使用显式 test-only adapter 验证匹配和错误；M09/M10 真实实现接入后再运行真实 capability 集成验收。

## 必须通过的验收

- 带 unsupported MPC/shell 的请求不因引擎支持 frame 而通过；explicit 无可用版本返回明确错误。
- 重复规范输入 plan hash 稳定，求解参数/输出/引擎版本改变 hash 改变。
- auto 选择理由可审阅；模型耦合不能拆成不同引擎求解后拼接。
- 未安装的可选引擎与测试 fake 不出现在生产能力中。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不实现 solver 算法，不在 planner 提交计算进程，不从上游 README 自动生成全部已支持能力。

## 交付与下一模块

adapter 协议、能力报告、计划 fixture/hash 规则，以及真实 adapter 接入验收接口。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

