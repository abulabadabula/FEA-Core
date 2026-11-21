# M05 身份、授权与 RLS

实现入口：`application/security/service.py`、`infrastructure/identity/`、`api/dependencies/security.py`。M05 增加真实身份与项目权限查询；M06 已复用这些边界提供 [模型发布路由](revision-publication.md)。求解/job/artifact 路由仍未实现。

## 身份来源

| profile/credential | 实际路径 |
| --- | --- |
| local | operator bootstrap 一个本地主体/个人 tenant；随机凭据经数据库验证，不需要云账号 |
| local-team/cloud | 明确配置的 OIDC/Supabase 非对称 JWT；服务账号也可用有范围的 opaque credential |
| service | 独立 principal，绑定一个 tenant/project、动作上限、到期时间与撤销记录 |

固定 FEA_LOCAL_TOKEN 被明确拒绝。local-team/cloud 不接受 local kind 凭据，不将单用户会话伪装成多用户账号。服务凭据不是本地共享登录口令，默认不得管理项目/成员或取消其他主体任务。

OIDC 必须一起配置 FEA_IDENTITY_ISSUER、FEA_IDENTITY_AUDIENCE、FEA_IDENTITY_JWKS_URL。issuer/JWKS 固定 HTTPS；不跟随 JWKS redirect，不接受 token 的 jku/x5u/crit，不根据请求选择 provider。只接受 RS256（RSA ≥ 2048 bit）和 ES256/P-256；HS256/none/其他算法不支持。旧 Supabase 对称签名 token 不会自动降级接收。

验证签名、精确 issuer/audience、exp/iat/sub（nbf 存在时也验证），禁止缺项和过期；从私有 identity_bindings 根据已验证 issuer+subject 映射真实后端 user UUID。JWT 自带 user_id/tenant_id/role/scopes 不能创建权限或改主体。OIDC 新用户需先经明确的 operator/迁移供应已有主体和 binding；没有自动注册或猜测账号链接。

JWKS 上限 256 KiB/32 keys，网络 timeout 5 秒，默认缓存 300 秒。未知 kid 或签名失败允许有限刷新，刷新间隔至少 1 秒，支持新 kid 及同 kid 换钥。轮换刚发生且处于冷却期的请求可能需稍后重试；不使用无签名验证或无限请求替代正确校验。真实云账号/JWKS 网络集成尚未运行，测试用显式 key source 提供真实 RSA/EC 公钥，密码学验证和数据库 binding 都真实执行。

## 本地建立、轮换与撤销

先完成 Alembic upgrade head。operator 初始化连接与应用运行连接分开；FEA_IDENTITY_ADMIN_DATABASE_URL 必须由操作员显式设置为本机受控 PostgreSQL 的初始化账号，不能放到 API 配置或前端。初始化会写 users/tenants/memberships/private identity records，需受控管理权限；普通应用账号保持非 owner/非 superuser/非 BYPASSRLS。

从 backend 目录：

```powershell
New-Item -ItemType Directory -Force .fea-data | Out-Null
uv run --no-sync python scripts/local_identity.py bootstrap --output .fea-data/local-session.json
# CLI 输出 credential ID 和文件路径，不输出 token。
uv run --no-sync python scripts/local_identity.py rotate --credential-id <UUID> --output .fea-data/rotated-session.json
uv run --no-sync python scripts/local_identity.py revoke --credential-id <UUID>
```

输出路径必须是新文件，拒绝覆盖；POSIX mode 0600，Windows 先去除继承 ACL、授予当前用户 SID 权限，再写秘密。用标准 secrets 生成 256-bit 随机值，数据库只存 SHA-256 摘要；没有自创签名/密码学算法。文件在 ignored .fea-data 内，需由客户端读取并放 Authorization: Bearer header；不能放 URL 或打印到日志。

本地凭据有效期 30 天。bootstrap 已存在时拒绝重复建立；rotate 锁定当前未撤销凭据，原凭据撤销与新凭据写入同事务；不能反复轮换旧 ID 生成多份有效凭据。revoke 幂等。文件投递失败会使供应事务失败；CLI 在提交失败时清除该次新建文件。旧文件可由用户清理，其已撤销内容不再能认证。

## 项目与动作权限

普通成员需要 active tenant membership 与 active project membership；有效动作取两级角色交集。tenant owner/admin 可管理该 tenant 项目。可组合角色的未来扩展不能绕过当前动作检查。服务账号再与 credential scope 取交集。

| 角色 | 动作 |
| --- | --- |
| viewer | model:read、results:read |
| analyst | viewer + analysis:submit、analysis:cancel（本人）、results:export |
| editor | analyst + model:write、proposal:apply、optimization:run |
| admin/owner | 所有上述动作 + project:manage、analysis:cancel:any |

取消非管理员任务必须传入服务端从真实 job 读取的 resource_owner_id；缺失归属也拒绝，不能用请求 JSON 自报 owner。M13已将真实job归属读取、取消授权与状态事务接入JobService；HTTP取消路由仍留M15。

AuthorizationService.require 从数据库按 project UUID 发现真实 tenant，不相信客户端 tenant/user 字段。认证失败 401；无项目可见性（不存在/别租户/别项目/已撤权）统一 404；可见但无动作 403。不在错误中泄露资源内容、SQL、token 或哈希。

M05 新增的实际 HTTP 路由（M06 的项目/模型/草稿/发布路由另见协议）：

- GET /api/v1/auth/me：认证后返回 principal ID、kind、到期时间。
- GET /api/v1/projects/{project_id}/permissions：需要 model:read，返回该项目的有效动作。

实际 OpenAPI 从应用生成到 contracts/openapi.json；不会把未实现的 job/model API 生成为可用能力。

## 数据库隔离与连接复用

0003 在 0001/0002 上追加，不回写旧迁移：project_memberships.active、私有 identity_bindings/auth_credentials、窄认证函数和按 SELECT/INSERT/UPDATE/DELETE 分离的业务 RLS。

原9张业务表以及M12/M13新增8张均ENABLE/FORCE RLS。两张私有身份表ENABLE RLS、无普通策略、不给应用/worker账号SELECT/写权限；受控owner的SECURITY DEFINER函数固定search_path，认证查询不返回token/hash。私有表不FORCE，以便非运行账号的受控函数owner按PostgreSQL规则执行窄查询；它不是应用账号的owner/BYPASSRLS例外。helper只返回布尔授权状态，不能执行任意SQL。

在 M04 运行角色授权基础上增加（角色已由运维创建）：

```sql
GRANT EXECUTE ON FUNCTION fea.authenticate_token(text),
    fea.resolve_identity(text,text) TO fea_runtime;
```

不要授予私有表访问、schema CREATE 或 owner/BYPASSRLS。所有运行身份 store 与 UoW 都检查运行角色安全性。Supabase 的 browser/anon 角色不应使用这个服务器数据库账号或暴露 fea schema RPC。

事务上下文包括 tenant_id/principal_id/project_id/credential_id/binding_id/identity_expires_at，全部 SET LOCAL。身份发现阶段允许已认证主体查询自己的成员记录并发现可见项目，再构造完整 ProjectScope；完全无主体上下文仍没有数据。UoW 每次设置全部六项，不复用前一个请求的身份。

SQL 对每个业务访问检查 active membership、项目角色、凭据 scope/到期/撤销、binding active 与捕获身份到期。ProjectScope 新身份字段为可选，兼容 M04 可信内部调用；公开 API 必须使用身份服务生成的 scope，不能从请求构造或清空凭据字段。GUC 是可信服务器到数据库的上下文，不是可以直接授予客户端的身份凭据。

## 服务账号与重新验权

IdentityAdministrator 是独立 operator adapter，未装配到 API 运行池。issue_service 要求 active tenant owner/admin、明确 project、非空动作集合和 ≤90 天有效期；为服务建独立 user/membership/credential。不允许 project:manage 或 analysis:cancel:any 的服务授权。数据库按当前 scope 限制访问，捕获旧对象也不会免除撤销检查。

调用方在 Worker 启动任务、SSE 重连、刷新下载之前调用 AuthorizationService.revalidate，重新读实际权限，不能使用旧 principal.scopes 缓存替代。JWT/凭据到期也拒绝；长任务若需要独立执行授权，应由 M13 定义有预算/期限的委托，不能清空 credential/expiry 绕过。

M12/M13已有实际artifact/job/attempt/events、受限metadata与生命周期；认领和heartbeat保留并重验原提交身份、credential/binding/到期，撤权排队任务退款取消，执行中请求停止。独立数值进程/原子结果发布及HTTP下载/SSE仍留M14/M15。M13还拒绝把全局queue worker数据库角色用作API scoped UoW/identity账号，普通API角色不能调用全局队列；权限供应、局限与实际验证见[持久队列](jobs.md)。

## 浏览器边界

allowed_origins/allowed_hosts 必须是明确列表，拒绝 wildcard；team/cloud origin 要 HTTPS，TLS 由部署层提供。默认 local 接受 localhost/127.0.0.1 的 5173/8000 origin；带 Origin 的请求必须匹配，Host 也校验，阻止 DNS rebinding。无 Origin 的 Bearer SDK 请求可用；浏览器 cross-site 没有可信 Origin 时拒绝。Bearer 不从 URL 提取。

默认不接收 Cookie。cookie_auth 开启后，Cookie 请求需要可信 Origin 或 same-origin Fetch Metadata；非安全方法还需要 fea_csrf Cookie 与 X-CSRF-Token 常量时间比较，Cookie/Bearer 混用拒绝。这里实现并测试接收边界，不提供登录/Set-Cookie 路由；将来提供 cookie session 的模块必须设置 Secure/HttpOnly/SameSite 并使用独立随机 CSRF 值。当前产品可直接使用 Bearer；前端登录/provider 接线仍属 M16。

普通 pytest 明确不包含数据库验收；真实 RLS/供应测试使用 scripts/run_postgres_tests.py。具体数量、版本、未运行项与日志见 implementation-notes/M05.md。
