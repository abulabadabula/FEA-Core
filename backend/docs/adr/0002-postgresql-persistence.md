# ADR 0002：M04 持久层边界

日期：2026-10-22；模块 READY_FOR_REVIEW，未代表完整 P1 发布。

1. 使用 PostgreSQL 17 本地验证；Python 3.12 + SQLAlchemy 2.0 + Alembic + psycopg 3，同步短事务。DB I/O 留在 infrastructure，领域只提供 DTO/ports。当前没有长任务或数值循环进入事务。
2. 独立 fea schema 保留 Supabase public.projects 不变；项目 UUID 由可信服务传入。远端实际结构未核验，只交付预检/回填方案，不能自动迁移生产。
3. ProjectScope 绑定单次 UoW；三个上下文用事务级 set_config，默认回滚。RLS 同时约束 tenant、active membership、project，默认无上下文拒绝读取。M05 再提供身份验证、动作 scope 和细粒度项目角色，不将 GUC 当身份凭据。
4. Revision 使用 JSONB 投影 + 原始 bytes 双存；hash/version、库快照和复合外键都由数据库校验，服务读回还校验 hash。JSONB canonical 投影从规范 envelope 解析，不从未排序输入另做一份，避免无序对象集合引起不一致。
5. 正式 revision 不 UPDATE/DELETE；grant 与 trigger 两层防护。head/draft 用 version CAS，head 还比较旧 UUID；同事务内失败会回滚新 revision。M06 负责发布用例，M36 负责合法保留/清理流程。
6. 初始迁移拆身份/项目与模型存储两版，冻结历史 DDL；无需 pgcrypto。数据迁移不提供假无损 downgrade；后续以备份/forward repair 处理。数据库默认应用角色不是 owner/superuser/BYPASSRLS。
7. jobs/plans/results/AI/optimization 不提前建空表。相关 ports 表明同事务/作用域责任，但运行适配器必须由实际所属模块交付。
8. 测试使用可重复的新 PostgreSQL cluster 和最小权限应用账号，不接触系统服务；Windows 管理子进程输出写文件，避免后台 postgres 继承 PIPE 导致等待挂起。测试后必须关闭该实例，并保留脱敏结果证据。

实际技术验证见 M04 note；Linux/云/Supabase/认证/求解仍有各自未运行项，不由此 ADR 宣称完成。
