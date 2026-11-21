> 2026-11-22 费用政策覆盖本文原有的云端启用步骤：Actions 禁用，测试仅本地，Vercel 自动部署/Queues/Sandbox/FEA Cron 关闭。不要执行旧的启用或服务器验收指令。当前状态见 [费用控制说明](FREE-TIER-POLICY.zh-CN.md)。

# FEA 云端运行与验收

当前 Production 仍为建模模式：`FEA_CLOUD_ANALYSIS_ENABLED=false`、`FEA_SOLVER_ALLOWLIST=[]`。独立 `codex/cloud-e2e-acceptance` Preview 分支用于固定合成算例，专用探针密钥不接受用户身份、模型、命令或存储位置输入；该入口不合入 main。

## 调度与数据库

Cron 的逐条审计、真实运行记录和精确回滚见 [Cron 审计](../backend/deploy/cloud-cron-audit.zh-CN.md)。真实调度已返回 HTTP 200；回滚只移除 FEA 作业及专用 Vault 槽位。原项目及 Auth 配置保留。

`cloud-queue.sql` 显式登记云端任务、预留额度并写 outbox，没有在普通作业表上安装触发器。`cloud-observations.sql` 仅新增 FEA 运行证据表和两个固定用途函数。API 只能读取接受任务、调度新鲜度和私有队列验收状态三个布尔值。Worker 只能更新时间戳和独立实例栅栏，不能伪造队列验收证据。队列证明必须由运营验收后记录，并在七天后过期；调度时间超过六分钟失效。

云端领取在同一事务登记 attempt_id 与 180 秒冷却。正常确认销毁独立 VM 后，按 attempt_id 提前释放；旧持有者不能清除新栅栏。函数被终止或创建响应不明时保留冷却，覆盖有界创建操作 90 秒与独立 VM 寿命 75 秒，避免数据库回收租约后立刻重叠创建。Windows 默认领取不使用这些对象或回调。

## 就绪与额度

云端 readiness 只读取固定私有校验文件、快照元数据和数据库证据，不创建 Sandbox。校验文件路径由代码固定，内容为 `fea-core-cloud-readiness/1` 加换行，必须通过完整 SHA-256 检查。快照必须为 created 且剩余有效期超过 90 秒。它不把持续运行的 Windows Worker/Scheduler 心跳作为云端条件。

当前上限：全站每日三次、每账号每日两次、每月三十次，单并发，每任务最多三代，单次数值执行 30 秒、512 MiB、300 DOF，输入和单对象上限 1 MiB。客户端既有静力请求默认 512 MiB；首个专用验收请求选了 256 MiB，真实子进程失败并已结算，记录保留，未重置额度。不得把终止任务改回排队或清零计数来规避限制。

## 当前验证边界

本地真实 PostgreSQL 的云端登记、恢复、隔离及孤儿实例栅栏八项通过；Windows readiness 两项回归通过；云端模式、SDK 文件边界及私有消费四十三项通过。完整数据库作业到私有结果发布及三个产物跨部署核验已通过，位移和反力符合解析值，见 `backend/examples/cloud-deployment/queue-evidence.json`。真实云端 readiness 已返回 200。运营探针不等于受邀用户的 Supabase JWT 浏览器登录验收；双账号隔离、远程强制中断恢复和平台额度账单仍需补齐。

Windows 2D/3D 的构建前端、真实 Worker、独立 PostgreSQL、刷新恢复及 API/SDK/解析值检查两项通过，源代码冻结和 native-only gate 均通过。见 `backend/examples/cloud-deployment/windows-browser-evidence.json`。原有浏览器测试发现结果标题包含多余乱码，已修正标题并重新构建、重跑通过。

真实账号额度耗尽返回 429 `CLOUD_QUOTA_EXHAUSTED`；暂停新分析返回 503 `CLOUD_ANALYSIS_PAUSED` 且 readiness 同步失效，恢复后状态正常。独立 Preview 已回退到上一部署、确认旧路由生效，再恢复当前版本；Production 别名未改动。已完成作业的重复与错误代次消息实际送达私有消费者后，仍为一次尝试、一份结果、额度计数不变，运行中 Sandbox 为零。见 `backend/examples/cloud-deployment/operations-evidence.json`。

## Supabase 登录与 FEA 工作区开通

Supabase 登录成功不会自动获得 FEA 工作区权限。后端先验证非对称 JWT，再以 issuer 和 subject 查询 `fea.identity_bindings`，并检查 FEA 成员权限。现有 Auth 账户如果没有绑定，会返回 `AUTH_INVALID`；不能通过关闭鉴权、读取其他用户记录或让所有注册账户自动加入工作区修复。

本次实际遇到一个用户指定的替代登录账户缺少绑定。仅按该精确邮箱检查确认账户后，为它新增独立 FEA principal、OIDC 绑定，以及本次专用 demo 工作区/项目的管理员成员关系。没有修改 Supabase Auth、密码、现有账户绑定或原业务数据。通过受限 API 数据库登录验证了列表和新建/读取/改名/软删除临时项目。现有 JWT 可在刷新页面后重新解析，无需重置密码；浏览器结果仍需用户确认。

后续邀请账号必须采用同样的显式运营开通流程：先确认指定且由用户控制的 Auth subject，只给目标 FEA 工作区添加所需成员权限，再绑定 issuer/subject。不要列举其他邮箱、把用户密码交给运营脚本，或把存储服务端密钥用于 Auth 管理。
