> 2026-11-22 费用政策覆盖本文原有的云端启用步骤：Actions 禁用，测试仅本地，Vercel 自动部署/Queues/Sandbox/FEA Cron 关闭。不要执行旧的启用或服务器验收指令。当前状态见 [费用控制说明](../../docs/FREE-TIER-POLICY.zh-CN.md)。

# FEA Cron 变更审计

审计日期：2026-11-21。目标仅为 Supabase 项目 `lokiupxjwajjrpafcweu` 的 FEA 补偿调度。审计前未执行远程 Cron 安装 SQL。

## 逐条语句和影响

| 文件 / 语句 | 作用与边界 |
| --- | --- |
| prepare / `CREATE EXTENSION IF NOT EXISTS pg_cron` | 当前未安装；只启用一次，位于 `pg_catalog`。没有 DROP、升级或重建扩展。 |
| prepare / `CREATE EXTENSION IF NOT EXISTS pg_net` | 当前未安装；只启用一次，位于 `extensions`，由扩展建立自己的网络请求对象。不改既有业务表。 |
| prepare / `CREATE FUNCTION fea._provision_compensation_secret_v1(text)` | 临时、固定用途的服务端引导函数。使用 CREATE 而非 REPLACE，名称冲突即停止。只能新建下述专用 Vault 槽位，已存在不同值/用途时拒绝覆盖；只返回 UUID。 |
| prepare / REVOKE、GRANT、COMMENT | 撤销 PUBLIC 执行权，只暂时允许现有受限 `fea_core_worker` 调用该新函数。不授予 Vault 表、其他密钥或 Cron 管理权限。 |
| 本地参数化 SELECT | 从 ACL 受限且被 Git 忽略的文件读取专用密钥，以 TLS 下的绑定参数传给上述函数；没有 SQL 密钥字面量，不输出值。Vault 仅新增指定 FEA 元数据行。 |
| install / 两条 CREATE EXTENSION IF NOT EXISTS | 允许重复安装；已启用的扩展保持原样。 |
| install / DO 块 | 取得本安装的事务锁，确认专用 Vault 名称和用途标记；仅检查项目限定的唯一 Cron 名称。不存在时创建；已存在且调度、命令、数据库、所有者及 active 完全一致时不更新；冲突即停止。 |
| install / `DROP FUNCTION IF EXISTS fea._provision_compensation_secret_v1(text)` | 关闭并清理本次新建的临时引导函数，正式运行时不保留该 Vault 管理入口。 |

唯一 Cron 名称：`fea_core_compensation_lokiupxjwajjrpafcweu_v1`。专用 Vault 名称：`fea_core_compensation_key_lokiupxjwajjrpafcweu_v1`。用途标记：`FEA-Core dedicated compensation bearer key (managed v1)`。安装前两个名称均不存在；`pg_cron`、`pg_net` 未安装，现有 `supabase_vault 0.3.1` 保留。

调度每 2 分钟 POST 到新后端的 `/api/v1/internal/cloud/compensate`，请求超时 30 秒。Cron 存储的命令只有 Vault 名称引用，没有密钥值。新增扩展会新增自己的系统对象；新增任务和密钥会写入其专用元数据表。这些是本次授权的新增元数据，不是对已有业务、用户或 Auth 数据的更新。

## 既有资源与密钥保护

托管权限实测：Supabase 不允许对 `cron.job` 执行 SELECT FOR UPDATE。首次安装因此整体回滚，未创建任务。最终版本对 Cron 元数据仅 SELECT，使用本安装专属的 advisory transaction lock 串行化安装/回滚，不增加任何 Cron 表写权限；创建和删除只调用扩展公开的 schedule/unschedule 函数。

SQL 不含对 `public.projects`、`auth`、`storage` 或 FEA 业务表的 ALTER/UPDATE/DELETE，也不操作任何其他 Cron 名称。审计前聚合基线为原项目 2 行、Auth 用户 3 个、其他桶 2 个、其他对象 2 个；只读取计数，没有读取用户邮箱或密钥内容。执行后复查同一组计数。

数据库当前 `log_statement=ddl`、`log_parameter_max_length_on_error=0`。DDL 和迁移历史不含密钥字面量；参数化引导调用不输出密钥，错误不输出参数。Vercel 中对应值为 `FEA_CLOUD_COMPENSATION_KEY`、类型 Sensitive，仅在后端 Production/Preview；没有传入前端项目、`VITE_*` 变量、任务消息、Sandbox 或应用日志。后端使用 `SecretStr` 和固定错误码，鉴权头不进入产品日志。CLI 直接读受限文件，响应静默。

## 重复补偿与失败

补偿不新建分析作业，只扫描显式登记的云端 outbox。`(job_id,generation)` 为唯一键；恢复插入使用 ON CONFLICT DO NOTHING。并发扫描使用 FOR UPDATE SKIP LOCKED，并在同一事务递增发送轮次和下次时间。

队列信号允许重复。数据库只领取指定 job_id 和下一合法代次；同代次并发通知只有一个租约持有者，旧代次无法再次领取。发布和结算还检查 attempt_id、worker_id、fencing_token 及有效租约。只有失败后的合法新代次可以重试，最多 3 次；这不是新建第二个作业或重复发布/扣费。Sandbox 使用 attempt_id 派生的固定名称，避免创建请求的传输重试分配额外同代次实例。

本机独立 PostgreSQL 的云端事务/恢复/隔离测试 13 项通过；另有 4 项真实 PL/pgSQL 安装逻辑测试，使用本地扩展 API 桩验证重复安装、冲突不覆盖、密钥槽不覆盖、重复回滚及保留无关资源。该测试不冒充真实 pg_cron/pg_net 启用验收；真实扩展与调度在本审计完成后再验证。原 HTTP/SSE/结果下载共 18 项已分批通过。

## 真实安装验收

审计完成后已在目标项目启用 `pg_cron 1.6.4`、`pg_net 0.20.4`，没有删除或重建扩展。重复安装后 FEA Cron 仍为唯一一条、jobid=1，专用 Vault 槽位仍为一条，临时引导函数已删除。没有其他 Cron 任务。原项目 2 行、Auth 用户 3 个、其他桶 2 个、其他对象 2 个，与审计基线一致。

2026-11-21 09:50、09:52、09:54 UTC 的真实调度均成功；对应 pg_net 响应均为 HTTP 200、未超时，响应为 recovered/expired/sent/pending 全零。当前分析开关关闭，因此这些健康补偿请求没有创建 Sandbox。这里只记录 FEA 固定响应，没有读取或记录请求鉴权头或 Vault 明文。

## 精确回滚

使用同目录的 `cloud-cron-rollback.sql`。它先核对唯一名称、所有者、数据库、目标端点及 Vault 用途标记，然后仅 unschedule 该 FEA 作业、删除该专用 Vault 行。冲突时整个 DO 块回滚，不删除其他资源；重复运行无效果。

回滚不 DROP 扩展、schema、业务表、模型、任务、结果或 Auth 配置。已在途的补偿请求可能完成，仍受同样的幂等与发布栅栏约束。若安装在密钥引导阶段中断，应先由运营路径撤销/删除本安装的临时引导函数，再执行精确回滚；正常安装末尾已自动删除该函数。
