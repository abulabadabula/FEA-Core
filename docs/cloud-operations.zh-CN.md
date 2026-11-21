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

本地真实 PostgreSQL 的云端登记、恢复、隔离及孤儿实例栅栏八项通过；Windows readiness 两项回归通过；云端模式、SDK 文件边界及私有消费四十三项通过。Vercel SDK 到 LF 快照的独立实际求解此前已通过，完整数据库作业到私有结果发布仍在验收。运营探针不等于受邀用户的 Supabase JWT 浏览器登录验收。
