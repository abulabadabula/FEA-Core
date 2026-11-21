# M04：数据库、迁移与 Repository——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M02](./M02-domain-contracts-units.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。建立 PostgreSQL 业务持久层与可迁移 schema，保护租户归属和模型/结果引用完整性。

## 代码归属

infrastructure/db/、application/ports/repositories.py（如已存在则复用）、migrations/、tests/integration/db/、docs/schema/。

## 接口与数据责任

UnitOfWork、ProjectRepository、RevisionRepository、PlanRepository、JobRepository、ResultRepository 的事务边界；组合外键绑定 tenant/project；领域对象不暴露 ORM。

## 实施步骤

1. 实现核心 users/tenants/memberships/projects/models/branches/drafts/revisions 表与独立 ORM mapping；jobs/results/agent/optimization 表按模块迁移扩展，不提前堆空业务。
2. 为不可变 revision 实现数据库权限或触发约束，禁止应用角色 UPDATE 已发布内容；head 可用 CAS 更新。保留 source/canonical JSONB 与 hash/version。
3. 定义组合唯一键/外键和索引，阻止同 UUID 参数被拼成跨项目引用；对大 JSONB 不默认全字段索引。
4. 提供可注入的 transaction/session 管理，短事务、连接池清理和失败回滚。预留事务级 principal/tenant 上下文给 M05，默认没有上下文不得暴露用户数据。
5. 使用 Alembic 等已选择工具提供从空库升级及已有版本升级路径；迁移对数据破坏的风险明确，回退无法无损时使用 forward repair 与备份方案而非假 downgrade。
6. 对现有 Supabase projects 只生成映射/回填方案，保持 project ID；未知远端 schema 先检查，不擅自对真实库执行迁移。

## 必须通过的验收

- 真实 disposable PostgreSQL 上 migration upgrade、repository CRUD、约束和事务 rollback 通过。
- 跨 tenant/project 外键写入失败；已发布 revision 不可被应用角色修改。
- 并发 head CAS 只有一个成功；连接复用不遗留事务/租户上下文。
- 同一迁移集可初始化新本地库，已有数据迁移在 fixture 上保留 ID 与内容。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

SQLite/in-memory 测试不能替代数据库验收；不创建生产账号或使用超级用户当正常应用角色。

## 交付与下一模块

ER/表约束摘要、真实迁移命令、测试库启动方法、Repository 事务语义及 M05/M13 扩展点。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

