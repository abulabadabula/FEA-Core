# M06：项目、模型与不可变版本——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M03](./M03-frontend-importers-sections.md)、[M04](./M04-database-repositories.md)、[M05](./M05-identity-authorization.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。实现项目和模型版本用例，确保保存成功后计算能读取完整、不可变的确定版本。

## 代码归属

application/projects/、application/models/、infrastructure/db/repositories/、migrations/、tests/integration/revisions/。

## 接口与数据责任

CreateProject、CreateModel、SaveDraft、PublishRevision、GetRevision、UpdateBranchHead；revision 发布接受 source profile、完整 payload、base revision 与 ETag。结构校验复用 M02/M03；深层模型检查通过 M07 port 集成。

## 实施步骤

1. 实现多用户多项目 CRUD 与 membership 检查，沿用现有项目 ID；删除先逻辑标记，物理清理由 M36。
2. 草稿可编辑且有 ETag，正式 revision 冻结原始 JSON、规范数据、library snapshot、mapping、hash 和 provenance。
3. 发布事务保存 revision/验证摘要并 CAS 更新 branch head，返回新 revision/ETag；冲突保持原草稿内容，不能 last-write-wins 覆盖。
4. 材料/截面库共享可用于选取，但 revision 内保存确切快照；计算不可再动态跟随 library 更新。
5. 实现读取、分页版本历史、基础分支候选和比较元数据；不返回未授权子资源。正式模型可保存未达分析要求的结构问题，但必须有 readiness 诊断并禁止运行。
6. 为 Supabase 草稿直写提供受控发布接口的应用服务；任何路径都不能绕过规范化和不可变性。

## 必须通过的验收

- 并发两次 publish 只有一个更新 head，另一方 412/领域冲突且编辑内容可恢复。
- 更新全局材料库不改变旧 revision；源 JSON 和 canonical hash 可复核。
- 第二租户无法通过 revision/model/branch ID 读取、比较或发布数据。
- 草稿缺 J 可以保存，正式求解 readiness 不通过；有效 fixture 可被 Worker 所需 repository 读取。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不把每次鼠标动作都自动创建正式版本，不在此模块运行求解，不进行真实项目清空或自动合并冲突。

## 交付与下一模块

发布/读取用例、事务/ETag 语义、版本 fixture 与 API 可调用服务。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

