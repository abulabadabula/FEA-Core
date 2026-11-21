# M04 PostgreSQL 持久层

所有表位于独立 `fea` schema；不修改既有 `public.projects`、Supabase `auth` 或远端 RLS。应用入口仍未开放项目/版本 HTTP API；本模块只交付持久层基础。

## 表与引用

```mermaid
erDiagram
    users ||--o{ memberships : belongs
    tenants ||--o{ memberships : has
    tenants ||--o{ projects : owns
    projects ||--o{ project_memberships : assigns
    memberships ||--o{ project_memberships : authorizes
    projects ||--o{ models : contains
    models ||--o{ model_branches : branches
    model_branches ||--o| model_drafts : edits
    model_branches ||--o{ model_revisions : originates
    model_branches }o--o| model_revisions : head
```

| 表 | 关键约束 |
| --- | --- |
| users | UUID 主键；唯一 external_subject（provider 语义由 M05 定义） |
| tenants | UUID 主键，非空名字 |
| memberships | tenant/user 组合主键、两侧外键、active 与有限 role 值 |
| projects | 保留调用方 project UUID；tenant/id 组合唯一；created_by 必须属于该 tenant |
| project_memberships | tenant/project/user 组合主键；引用同租户项目与成员 |
| models | tenant/project/id 与 tenant/project/id/dimension 唯一；dimension 2 或 3 |
| model_branches | tenant/project/model/id 唯一；每模型分支名字唯一；head 引用同模型 revision；version ≥ 0 |
| model_drafts | 每分支一份草稿；组合外键锁定 tenant/project/model/branch；JSONB 对象、version ≥ 0 |
| model_revisions | 同作用域的模型/维度、origin branch、base revision 和作者外键；不可 UPDATE/DELETE |

引用不只依赖 UUID。已知其他租户或项目的 UUID 不能拼接成有效外键；head/base 也不能指向同项目的另一模型。分支 head 可引用同模型其他分支的历史版本，为 M06 方案分支保留合法路径。

索引只覆盖明确查询：projects `(tenant_id, created_at)`、models `(tenant_id, project_id)`、revisions `(tenant_id, project_id, created_at)`，以及各组合唯一/主键索引。没有给大型 JSONB 全字段建 GIN。

## 不可变快照

Revision 同时保存：source_json/canonical_json/library_snapshot JSONB、原始 source_bytes、规范 canonical_bytes、source_hash/content_hash、schema/canonicalizer/source profile、作者、时间和 base。

- source_hash 对原始字节；content_hash 对 `fea-canonical-json/1` envelope 字节。JSONB 重排键不会重写原文。
- PostgreSQL 内置 sha256 检查 bytes/hash 一致，不依赖 pgcrypto 扩展。
- 原文 bytes 的 JSONB 值必须等于 source_json；规范 envelope 的 model、canonicalizer 必须存在并匹配冻结字段。使用 NULL-safe 比较，缺 key 不能借 CHECK 的 NULL 语义通过。
- library_snapshot 必须等于原文 library，未提供时为 `{}`；规范模型的材料/截面也在 canonical_json 中冻结。
- schema_version/dimension 必须与 canonical_json 一致；已知 SI 契约由 M02/M03 负责，模型几何/DOF/分析可行性由 M07/M08 负责。
- 应用角色只有 revision SELECT/INSERT；防御性 trigger 即使误授 UPDATE/DELETE 仍拒绝变更。未来受保留策略控制的物理清理由 M36 专门迁移设计，当前不提供绕过入口。

Repository 读取还复核 hash 与规范化字节。`ModelRevisionSnapshot.source_json` 是原文 bytes，`canonical_json` 是规范 envelope bytes，沿用 M02 端口；数据库中的同名 JSONB 列是可查询投影，两者不能混淆。

## RLS 与身份边界

9 张业务表全部 ENABLE + FORCE RLS。事务用 `set_config(..., true)` 设置 fea.tenant_id、fea.principal_id、fea.project_id；无上下文看不到业务行。memberships 只显示当前主体在当前 tenant 的记录，其他业务表需要 active membership，项目业务还限定当前 project。

这是 M04 的历史隔离基线。ProjectScope 必须由可信应用调用者提供；数据库自定义设置本身不是 JWT 验证。应用角色不能直接创建/修改私有身份与成员记录。M05 的实际认证、角色/动作、凭据与六项事务上下文见 [security.md](../security.md)；M06 的项目发现、逻辑删除/父资源 RLS、双 ETag 发布见 [revision-publication.md](../revision-publication.md)，应结合后续迁移理解当前策略。

迁移/受控身份初始化与运行账号分开。运行账号须 NOSUPERUSER/NOBYPASSRLS、非 fea 表 owner（含继承 owner 权限），UoW 会拒绝不安全角色。不使用生产 superuser 做应用连接。测试专用 admin 只负责新建 disposable cluster、迁移和 synthetic 身份；Repository 实际用独立最小权限角色运行。

推荐由运维对已创建的运行账号授予：

```sql
GRANT USAGE ON SCHEMA fea TO fea_runtime;
GRANT SELECT ON fea.users, fea.tenants, fea.memberships,
    fea.project_memberships TO fea_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON fea.projects, fea.models,
    fea.model_branches, fea.model_drafts TO fea_runtime;
GRANT SELECT, INSERT ON fea.model_revisions TO fea_runtime;
GRANT SELECT, INSERT, UPDATE ON fea.artifacts TO fea_runtime;
GRANT SELECT, INSERT ON fea.analysis_plans, fea.job_events, fea.queue_budget_ledger TO fea_runtime;
GRANT SELECT ON fea.job_attempts TO fea_runtime;
GRANT SELECT, INSERT, UPDATE ON fea.analysis_jobs, fea.tenant_queue_budgets,
    fea.project_queue_budgets TO fea_runtime;
```

该片段不创建账号、不授予 owner/BYPASSRLS/TRUNCATE；生产角色供应属于部署/身份模块。测试启动器只创建测试实例内的随机角色。

## 迁移

从 backend 目录执行（操作员显式配置独立迁移连接）：

```powershell
$env:FEA_MIGRATION_DATABASE_URL = 'postgresql://migration_role:REPLACE_ME@127.0.0.1:5432/fea'
uv run --no-sync alembic upgrade head
uv run --no-sync alembic check
```

离线审阅 SQL：`uv run --no-sync alembic upgrade head --sql`。应用 import/startup 不连接或迁移数据库。迁移冻结实际 PostgreSQL DDL，不从未来 ORM metadata 动态 create_all：

1. 0001_identity_projects：身份归属、项目及隔离策略。
2. 0002_model_storage：模型/分支/草稿/版本、组合外键、快照约束和不可变 trigger。
3. 0003_identity_authorization：两张私有身份表、窄认证函数、角色/动作 RLS 和身份重验。
4. 0004_revision_publication：逻辑删除、草稿源文/base、不可变 publication metadata、历史索引和受限项目发现。

在 disposable fixture 上从 0001 升级保留 project UUID、tenant、作者、名称以及既有 public.projects 内容。重复 upgrade head 无额外变化。Alembic check 对照 ORM mapping；CHECK/RLS/trigger 的行为另外通过真实 SQL 测试，不能只靠 autogenerate 证明。

这两份初始迁移尚未发布到用户/生产环境。后续发布后不回写旧迁移，以追加迁移处理变更。downgrade 明确拒绝数据破坏，返回 FORWARD_REPAIR_REQUIRED；实际事故先验证 DB/对象存储备份，再设计 forward repair 或隔离恢复（M36），不声称能无损 drop 表回滚。

## 重复验证

```powershell
uv run --no-sync python scripts/run_postgres_tests.py --pg-bin 'C:/path/to/pgsql/bin'
```

可使用 PATH 中的 initdb/pg_ctl，或默认 ignored `.tools/postgresql/pgsql/bin`；FEA_PG_BIN 也可指定。Windows 的官方便携包来自 [PostgreSQL Windows 下载入口](https://www.postgresql.org/download/windows/) 指向的 [EDB 二进制页](https://www.enterprisedb.com/download-postgresql-binaries)。Linux 可指定 `/usr/lib/postgresql/17/bin`，以普通用户运行 initdb。

启动器只在 `.pg-test/run-*` 创建新 cluster，随机端口绑定 127.0.0.1，SCRAM 随机密码，使用新 `fea_test_*` 数据库；不安装系统服务。Windows 子进程无可见窗口。测试后在 finally 关闭本实例，保留 ignored 日志/JUnit/result.json 以复核。密码不写日志或报告；标准输出中的数据库 URL 脱敏。

已有 disposable 实例也可显式运行 `pytest --run-postgres tests/integration/db`，需 FEA_TEST_ADMIN_URL 指向本机且库名以 fea_test_ 开头。普通 pytest 明确报告数据库测试未运行；不会把 skip/内存测试当数据库验收。Ubuntu CI 使用专用 PostgreSQL 17 service；本地实际验证的平台和版本见 M04 note。
