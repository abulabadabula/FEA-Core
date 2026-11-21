# M19：模型命令、提案与参数化建模——代码生成提示词

阶段：P2；相对工作量：L（不是工期承诺）。

前置模块：[M06](M06-projects-model-revisions.md)、[M07](M07-validation-compilation.md)、[M15](M15-rest-events-results.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

实现可审阅、可重复、可原子应用的模型命令和参数化模板，作为智能建模与优化的确定性基础。

## 代码归属

application/model_commands/、application/proposals/、domain/templates/、migrations/、tests/integration/proposals/。

## 接口与数据责任

typed commands、Proposal(base_revision,expected_head_etag,commands,scope,diff,validation)、ApplyProposal；不接受任意 JSON path 修改系统字段。

## 实施步骤

1. 实现 AddNode/AddFrame/AssignSection/SetSupport/CreateLoadCase 等首批类型化命令，实体引用和目标范围必须明确。
2. 命令在源 revision 副本上执行 dry-run，生成不可变候选/diff、对象增删改与物理影响、验证报告；不能预览时修改 main。
3. apply 重新授权并检查 base/ETag/前置值，整批事务成功或回滚；并发冲突不能覆盖他人编辑。
4. 实现规则型检查和修复提案：缺属性、重复/悬空节点、层对齐、自重重复、约束冲突；不自动补支座或猜真实材料。
5. 实现最小 2D/3D 框架参数模板，固定跨数、尺寸、层高、轴向、模板版本与参数来源；未知支座/荷载作为缺项或明确授权模板值。
6. 提供应用 API；供 AI/优化共用，不让 LLM 直接写库。模板参数更新应生成可追溯新差异。

## 必须通过的验收

- 预览不改正式 head；应用原子性、重复请求幂等、旧 ETag 拒绝和越权提案拒绝。
- 两层三跨模板节点/杆件数量和空间方向符合独立几何期望；m/mm 输入一致。
- 命令不能改 protected domains 或系统字段，缺工程参数不被悄悄猜测。
- 撤销/重做通过版本或前端一致协议，不丢材料、荷载和引用。

## 范围边界

不在此模块接入 LLM、不新增通用 execute Python 工具、不把 PDF 识别置信度当物理验证。

## 交付与下一模块

命令 schema、模板版本、proposal API/diff fixture、M29/M30 可用的确定性接口。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

