# M02：领域模型、单位与版本化契约——代码生成提示词

阶段：P0；相对工作量：L（不是工期承诺）。

前置模块：[M01](./M01-project-foundation.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。实现版本化领域模型与端口契约，使后续模块共享唯一的数据定义、单位与错误语义。

## 代码归属

domain/、application/ports/、contracts/、tests/unit/domain/、tests/contracts/、examples/canonical/，路径基于 src/fea_backend。

## 接口与数据责任

CanonicalModel、ModelRevisionSnapshot、AnalysisModel/EntityMap、AnalysisRequest/AnalysisPlan、SolverCapabilities、Issue、RawResult/ResultBundle、ResultManifest、Principal/ProjectScope、ArtifactRef。类型放置遵守 domain 不依赖 infrastructure；接口先定义最小必需字段，避免一开始支持所有未来物理特性。

## 实施步骤

1. 按 kind 定义 nodes/materials/sections/elements/supports/loads/cases/combinations/mass_sources/functions，区分 dimension、schema_version 与前端 version。区分不完整草稿和可计算规范模型。
2. 定义 SI 量纲、显式单位转换和全局/局部坐标语义；分离节点 translation/rotation 与 support force/moment 单位。输入拒绝 NaN/Infinity、无效 ID 与未知计算字段。
3. 实现 canonical serialization/hash，固定键顺序、数值表示、负零处理与 UTF-8；无序集合可排序，connectivity 和时间序列顺序必须保留。原 JSON hash 与规范模型 hash 分开。
4. 定义 Issue JSON Pointer、entity IDs、阶段、severity、retryability、错误 code；定义 capability 为 formulation/constraint/load/analysis/output 的组合约束。
5. 冻结 SolverAdapter 与 repository/artifact/dispatcher 等 ports 的最小输入输出。说明 RawResult 与 normalized ResultBundle 的归属，避免后续模块互相导入。
6. 生成 JSON Schema 与明确迁移入口；为尚未实现 kind 使用 unsupported 状态，不写伪装成功的数据转换。建立独立版本兼容测试。

## 必须通过的验收

- Architecture 的最小规范悬臂梁通过校验；错误引用、非有限值、未知计算字段被定位。
- 单位往返在规定精度内，2D E 和 3D MPa 不混淆；m/rad、N/N·m 不共享模糊 unit。
- 键顺序变化 hash 不变；真实材料/载荷/连接顺序变化 hash 改变；仅数值容差相近不强行相同。
- domain 可在没有 FastAPI/ORM/LLM/Pynite 的环境导入；schema 兼容性由真实样例验证。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不写数据库 CRUD、不开始求解、不承诺未来所有单元的完整字段；不得从 solver 私有对象反推公共 schema。

## 交付与下一模块

契约文件、schema/version 策略、ports 责任表和 fixtures；M03–M15 复用这些类型。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

