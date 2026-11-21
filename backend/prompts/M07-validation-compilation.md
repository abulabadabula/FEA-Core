# M07：模型验证与分析模型编译——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M02](./M02-domain-contracts-units.md)、[M03](./M03-frontend-importers-sections.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。把规范模型编译成与数据库和引擎无关的 AnalysisModel，并提供分层、可定位的确定性验证。

## 代码归属

preprocessing/validation/、preprocessing/compiler/、preprocessing/dofs/、preprocessing/mapping/、tests/unit/preprocessing/。

## 接口与数据责任

ValidationReport(revision_hash,validator_version,issues)、CompileRequest/AnalysisModel、EntityMap、DofMap；编译不得修改源 revision。网格/MPC 后续插件通过明确接口扩展。

## 实施步骤

1. 实现 schema/reference、几何、物理和 analysis readiness 的分层检查；问题附 entity ID 和 JSON Pointer，避免只能返回一长串日志。
2. 首期处理显式 node/frame/area 声明与基础支座，建立 source→analysis→solver mapping 和稳定局部 DOF 索引；unsupported shell/MPC 不是静默忽略。
3. 按相连单元激活 DOF；2D frame 用 UX/UY/RZ，continuum 仅 UX/UY。区分未使用节点、无刚度 DOF 和真实机构，不能删自由度绕过奇异。
4. 编译全局/局部轴、支座/给定位移、荷载模式和工况依赖，检测循环、缺引用、零长度、截面/材料缺失与不一致单位。
5. 对重复节点、构件相交、内部节点等产生可解释检查或明确分裂建议；不自动改变连接、支座或源对象。
6. 设计扩展点让 M21 网格、M22 MPC 和 M25 质量编译结果能进入同一 AnalysisModel；只实现当前可验证基础部分。

## 必须通过的验收

- 纯 plane 节点没有虚假 RZ，frame/plane 共节点只共享适合 DOF；所有 index 可反查源对象。
- 零长度、非法引用、循环工况、端释放机构嫌疑和缺 section 具有稳定定位。
- 编译前后 source hash 不变；相同输入/settings 产生确定映射。
- 对解析小梁支持非零给定位移的编译，数值求解留给 M09；不支持 feature 明确失败。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不生成通用 shell 网格，不以图形三角化顶替 FE mesh，不自动添加稳定化。

## 交付与下一模块

AnalysisModel/Mapping fixture、验证规则及可扩展边界；供数值内核和 planner 使用。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

