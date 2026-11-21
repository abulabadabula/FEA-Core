# ADR 0003：M05 身份与权限边界

日期：2026-10-22。实现状态与验收证据见 implementation-status.md / M05 note。

1. 身份由 provider 验证，授权由当前数据库角色/成员关系确定。JWT claims 不直接成为后端 principal/tenant 或动作列表；以 issuer+subject 显式绑定 user UUID。
2. local 不依赖云账户，使用随机 opaque token、数据库摘要/到期/撤销和私有凭据文件。local-team/cloud 只接受经配置 OIDC 或明确的项目服务账号，不共享固定本地会话。
3. JWT 使用 PyJWT/cryptography；只支持 RS256 与 ES256，固定 HTTPS JWKS，有限缓存/轮换，不接受动态 header URL 或 HS/none fallback。
4. 保留 M04 的 ProjectScope 和 Repository/UoW，追加可选 credential/binding/expiry 字段，不复制身份/事务模型。每次事务全部重设，SQL 层也检查有效期与撤权。
5. 业务 RLS 按动作执行，非 owner/admin 的权限为 tenant/project role 的交集，服务 scope 再限制。凭据私有表由非运行 owner 的窄 SECURITY DEFINER 查询，不把私有表 SELECT 权限授给应用或 browser。
6. 角色/任务所有权缺项默认拒绝。取消操作需真实 job owner，跨不可见项目 404，可见但动作不足 403。授权重验接口共用于未来 Worker/SSE/下载。
7. bootstrap/轮换/供应是显式 operator 工具，管理连接与运行池隔离；没有身份自动注册或推测既有 Supabase 归属。不新增模型/任务空接口。
8. Bearer 优先；接收 Cookie 必须 opt-in 且 Origin/CSRF 检查通过。Cookie 登录发行与 UI 连接留对应模块，不能把 middleware 通过当成登录产品完成。

新增 schema/契约均从真实类/route 生成；验证使用真实密码学、受限应用 DB role 和 disposable PostgreSQL。云端 provider/Linux/生产 TLS/完整任务权限验收单列，不借本地测试概括全部通过。
