# M05：身份、租户、项目权限与 RLS——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M04](./M04-database-repositories.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。统一云端与本地身份，落实项目级授权和数据库行级隔离。

## 代码归属

application/security/、infrastructure/identity/、api/dependencies/、infrastructure/db/policies/、migrations/、tests/security/。

## 接口与数据责任

IdentityProvider、Principal、ProjectScope、AuthorizationService；scope 细分 model/read/write、analysis/submit/cancel、results/read/export、proposal/apply、optimization/run。

## 实施步骤

1. 实现经配置的 Supabase/OIDC token 验证，验证签名、issuer、audience、expiry 与 JWKS 轮换；拒绝不可信算法与伪造主体。
2. 实现 local provider 的本地主体、随机凭据、bootstrap/轮换/撤销；凭据不出现在日志/URL。local-team 使用实际账户/OIDC，不把固定本地 token 分享成多用户。
3. 实现 tenant/project memberships 与角色到动作的映射，输入 project ID 也必须授权；跨租户不可见资源统一 404，已知资源无动作权限按契约 403。
4. 配置并验证 RLS、WITH CHECK、受限数据库角色和事务级身份上下文；正常应用角色不具有 owner/BYPASSRLS。系统 Worker 身份仅执行受控工作并复核 job scope。
5. 定义服务账号 project scope、到期和撤销；加入任务执行前/事件重连/下载刷新验权接口。
6. 配置 CORS/Origin 与 cookie 场景 CSRF；loopback profile 同样受凭据/Origin 保护。

## 必须通过的验收

- 两个租户、每租户两个项目及不同角色的读写/运行/取消/下载权限矩阵通过。
- JWT 过期、错误签名/issuer/audience、成员撤销及服务账号越界被拒绝。
- 用真实受限应用 DB role 运行 RLS 测试，不以超级用户的结果证明隔离。
- 连接池复用与后台任务上下文不泄漏；本地无云账户可完成身份建立。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不自创密码学算法、不把前端 user_id 过滤当安全边界、不把 Supabase service-role key 发给浏览器。

## 交付与下一模块

身份配置、权限矩阵、RLS 证据、撤销语义以及 API/Worker 接入方式。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

