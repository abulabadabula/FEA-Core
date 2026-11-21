> 2026-11-22 费用政策覆盖本文原有的云端启用步骤：Actions 禁用，测试仅本地，Vercel 自动部署/Queues/Sandbox/FEA Cron 关闭。不要执行旧的启用或服务器验收指令。当前状态见 [费用控制说明](FREE-TIER-POLICY.zh-CN.md)。

# FEA-Core 云端部署记录

更新时间：2026-11-21（Pacific/Auckland）。本记录区分已实测的建模部署与尚未验收的云端分析。

## 已创建和连接的资源

| 资源 | 配置 |
| --- | --- |
| GitHub 私有仓库 | https://github.com/abulabadabula/FEA-Core，生产分支 `main` |
| Vercel 前端 | `fea-core-frontend`，根目录 `frontend`，Vite，Node.js 22 |
| Vercel 后端 | `fea-core-backend`，根目录 `backend`，FastAPI，Python 3.12，Tokyo |
| 前端访问地址 | https://fea-core-frontend-jaysonren-6008s-projects.vercel.app |
| 后端访问地址 | https://fea-core-backend-jaysonren-6008s-projects.vercel.app |
| Supabase | 经用户明确同意复用 `lokiupxjwajjrpafcweu`，Tokyo；未创建第三个免费项目 |
| 新数据库对象 | 独立 `fea` schema；Alembic head `0027_material_static_diagnostics` |
| 数据库角色 | `fea_core_api`、`fea_core_worker`；无超级用户、BYPASSRLS 或建角色权限 |
| 私有桶 | `fea-core-artifacts`，非公开，单文件上限 1 MiB |

现有 Supabase 项目有用户、项目和存储对象。接入只新增 FEA 对象，保留原 `public.projects`、现有文件及 Auth 配置。首个工作区绑定用户明确指定的现有 Auth 账户，使用现有 ES256/JWKS 校验。没有创建或发送邀请邮件。

## 运行方式

`FEA_RUNTIME_MODE` 支持 `auto`、`windows_worker`、`vercel`、`modeling_only`。模式与 `FEA_PROFILE` 的身份含义独立。`auto` 在 `VERCEL=1` 且 `VERCEL_ENV=preview/production` 时选择 Vercel，原生 Windows 选择原 Worker，其他环境选择仅建模。Vercel development 或识别不完整时不自动启动 Windows Worker。

本次部署显式设置 `FEA_RUNTIME_MODE=vercel`，无需改变平台的系统环境变量暴露设置。云端 `FEA_SOLVER_ALLOWLIST=[]`，当前只开放建模。未通过 Queues/Sandbox 验收前，配置求解器会明确失败。Vercel 不把临时本地文件当作持久结果存储。

Windows 的 `Start-Local.ps1`、`Stop-Local.ps1` 和原 CLI 入口继续保留。旧配置无需添加运行模式变量。

## 环境变量和凭据

后端配置示例见 [backend/.env.vercel.example](../backend/.env.vercel.example)，前端见 [frontend/.env.vercel.example](../frontend/.env.vercel.example)。实际密码只保存在 ACL 受限且 Git 忽略的本地 `.env.cloud-*` 文件，以及 Vercel 敏感变量中。

数据库使用 TLS 的 Supavisor **session pooler**，端口 5432；应用池大小 1、溢出 0。运行时只使用受限 API 角色。Worker 凭据已创建并验证，尚未配置未实现的云端消费者。

前端已配置公开 Supabase URL/发布密钥、API URL、API project provider 和默认租户。后端 CORS 只允许本项目前端的两个已核实 HTTPS 地址。前端保留 Vercel 部署保护；按用户明确授权，仅新后端关闭平台 SSO，业务端点继续执行 JWT 和 RLS 权限验证。

用户已在新后端的 Production、Preview 中分别配置下列敏感变量：

| 环境变量 | 来源 |
| --- | --- |
| `AWS_ACCESS_KEY_ID` | Supabase Storage → S3 → Access Key ID |
| `AWS_SECRET_ACCESS_KEY` | 同一组 Secret Access Key |
| `FEA_ARTIFACT_SUPABASE_KEY` | Supabase API Keys 的服务器 Secret key；专用 REST 适配器使用 |

密钥在 [所选 Supabase 的 S3 页面](https://supabase.com/dashboard/project/lokiupxjwajjrpafcweu/storage/s3)生成，直接填入 [Vercel 后端环境变量](https://vercel.com/jaysonren-6008s-projects/fea-core-backend/settings/environment-variables)，不发送至聊天或提交 Git。该类密钥具有服务器端存储权限，探针固定只访问新桶。

用户已配置上述敏感变量。真实 S3 验收发现缺少完整 SHA-256，`If-None-Match` 写入也没有阻止覆盖；因此保留标准 S3 的严格校验，新增 `artifact_backend=supabase` 专用 REST 适配器。该适配器禁止 upsert，先暂存有上限的完整输入，再上传并完整读回计算 SHA-256；范围读取先校验整个对象，最多 1 MiB，不依赖供应商的 ETag/MD5 作为内容校验。

专用适配器已在独立 Preview 通过完整哈希、重复读取、范围读取、禁止覆盖、并发单一成功、匿名拒绝和篡改拒绝；另用两个不同部署实例完成同一对象的写入和校验读回，合成对象已清理。新代码部署后，经用户明确批准，已在 Production/Preview 激活 `FEA_ARTIFACT_BACKEND=supabase`、`FEA_ARTIFACT_MAX_BYTES=1048576` 及 URL/桶名。Production 部署 `dpl_HrhBtQ8UVUZxDNs1nrt4fwGMSrdd` 为 READY，稳定域名 readiness 返回 200。分析开关仍关闭。

## Sandbox 执行验收

Worker 数值调用新增可注入 `NumericalExecutor`，默认仍调用原 Windows `execute`。云端 SDK 延迟导入，仅安装可选 `cloud` 依赖时可用；固定版本 `vercel-sandbox==1.0.1`。`SandboxExecutor` 仅接受 native-2d 线性静力、300 DOF、30 秒、512 MiB、单 BLAS 线程和 1 MiB 输入/输出。每次恢复独立实例，无端口、禁止出网，不传数据库/存储/管理凭据。受信 Linux 监管程序设置 CPU、地址空间、文件及文件句柄上限，监控 CPU/RSS/日志/总输出并终止进程组。父端核验文件清单、类型、长度和 SHA-256，再调用原 `validate_output`；finally 销毁实例并保留源快照，另有 75 秒实例超时。

当前验收快照为 `snap_UBTu9HnkDcL37UHcU6QuyJvEwj3B`，约 954 MB，默认 7 天过期；不可将过期快照视为长期就绪。快照只含代码/依赖和版本清单，不含任务输入、结果或凭据。Python 3.12.16、NumPy 2.5.4、SciPy 1.18.1；wheel 和源码 SHA-256 见 [sandbox-evidence-lf.json](../backend/examples/cloud-deployment/sandbox-evidence-lf.json)。打包必须使用 `git -c core.autocrlf=false archive` 保持与 Function 相同的 Git 原始字节。旧 CRLF 快照的拒绝记录保留在原证据文件，不能用于 Function 的冻结计划。

真实恢复实例在 deny-all 下完成悬臂梁及原结果校验，位移与解析值一致，反力约 1000 N。实际验证超时、CPU、日志、取消、异常退出、符号链接、地址空间上限和进程树清理；验收实例已销毁。Windows 冻结计划因执行证明差异被正确拒绝，未修改旧冻结计划或弱化校验。

Vercel Preview `dpl_DBm2DLV36zC3E7ocQSJ6KD7CaSxz` 已通过 Function→SDK→Sandbox→父端原结果校验→销毁实例的完整调用，Function 生成的同一冻结计划无需改写。总耗时 11043 ms，求解 899 ms、CPU 738 ms、峰值内存 85041152 字节、输出 34182 字节，质量 passed，端点只允许专用探针令牌。SDK 使用 `command.wait()` 并行监控取消，避免非等待查询返回陈旧状态。后端构建完整安装本项目 wheel，保留版本元数据；只剔除 NumPy/SciPy 的发行物测试目录以满足函数大小上限，数值源文件和依赖版本不变。

新增 Sandbox 边界、官方嵌入式 Queues 投递和模式检查共 43 项通过；真实 Windows 数值子进程 14 项、原 PostgreSQL 队列 33 项通过。按任务/代次领取及短租约进程树取消 8 项通过。租约联动的真实云端队列演示仍待完成。

## 实测结果

- 前端：225 项测试通过；TypeScript 与 Vite 生产构建通过。
- 后端：53 项运行/HTTP/Windows 子进程等回归通过；后续 13 项部署边界检查和 23 项 JWT/令牌检查分别通过。
- 新增配置和模式文件的 Ruff、格式、严格类型检查通过。
- GitHub 全量 CI 尚未通过。已修正契约输入指纹的 CRLF/LF 差异，并在原有数据库集成测试中显式注入所测试的 Worker 模式；生产环境的自动识别规则不变。全量 Ruff 另有 1770 项原有代码静态检查问题，尚未整理；不能将本次局部检查视为全量发布验收。
- Vercel 真实 Python 3.12 构建完成。运行日志发现 src 布局导入问题，已在 `backend/main.py` 修复；函数依赖使用现有锁文件版本。
- 真实后端 `/api/v1/health/live` 返回 200；`/api/v1/health/ready` 返回 200、`modeling_only`，数据库、schema、role 均为 `ok`。
- 无 bearer token 的 `/api/v1/auth/me` 返回 401。
- 前端真实部署返回 200，包含应用模块入口。
- 真实 session pooler 客户端 TLS 验证通过。API 角色不是队列角色，Worker 属于队列角色；两者都不能 SELECT 原有 `public.projects`。
- 实际受限角色可解析指定 OIDC 绑定，完成合成模型创建、读取、改名、软删除；陌生 principal 读取返回 `RESOURCE_NOT_FOUND`。这是数据库/服务层验收，尚未替代真实浏览器登录验收。
- 已加固新 `fea` schema 函数的 search_path，保留既有 public/Auth 配置。
- 专用存储适配器及相关边界共 44 项检查通过；后续存储和启动日志脱敏 25 项检查通过，3 个源文件的严格类型检查通过。S3 不兼容和 REST 实测结果见 `backend/examples/cloud-deployment/storage-evidence.json`。

## 原计划的剩余工作

第 6 步代码已新增云端专用 `CloudUnitOfWork`、outbox、账号/全站 UTC 日配额及全站月配额，默认暂停接收新分析。配额上限为每账号每日 2 个、全站每日 3 个、每月 30 个作业，每作业最多沿用原 3 次尝试；云端单并发，30 秒、300 DOF、512 MiB、1 MiB 输入/输出。`deploy/cloud-queue.sql` 是独立附加迁移，没有全局作业触发器，Windows 不要求新表。私有订阅由 `[[tool.vercel.subscribers]]` 声明；提交后限时 2 秒尝试投递，失败仍保留已提交的 202，专用鉴权补偿端点负责漏投、云端租约回收和 15 分钟投递失败结算。补偿只访问显式登记的云端作业。

真实本地 PostgreSQL 已验证云端作业/outbox/配额原子提交、幂等、单并发、新旧代次、丢失通知重发、过期退款、全局表权限，以及暂停/回收对普通 Windows 作业无影响。新增孤儿 VM 栅栏与运行证据共八项数据库检查通过。官方 SDK 嵌入式投递、真实私有 Vercel push、Supabase Cron 和完整数据库到私有结果发布均已验收，附加迁移已应用。Production 分析仍关闭，验收仅在独立 Preview。

固定 512 MiB 悬臂梁真实结果为 UY=-0.005402160864345739 m、FY=999.9999999999995 N，与解析值一致，quality=passed。三个私有产物跨部署读回且 SHA-256 匹配；重复提交后仍只有一次尝试、一份结果。数值子进程 947 ms、CPU 779 ms、峰值 85147648 bytes，完整任务从持久提交到结束约 21.03 秒。证据见 [queue-evidence.json](../backend/examples/cloud-deployment/queue-evidence.json)。首次 256 MiB 合成请求失败并已结算，未清零额度或重写终态。

Cron 已完成逐条审计及真实调度，独立 Vault 密钥没有进入前端、任务或日志；见 [Cron 审计和回滚说明](../backend/deploy/cloud-cron-audit.zh-CN.md)。云端 readiness 使用私有校验文件、快照元数据、队列证明和调度时间，不启动 Sandbox。前端兼容云端额外检查组，并显示暂停、额度、超限和未知提交的恢复提示。运维边界见 [cloud-operations.zh-CN.md](cloud-operations.zh-CN.md)。

| 步骤 | 当前状态 |
| --- | --- |
| 1 运行识别与 Windows 基线 | 模式和关键回归通过；真实 Windows 2D/3D 浏览器→API→独立 PostgreSQL→Worker→结果/刷新/API/SDK 验收两项通过 |
| 2 Vercel HTTP | 已实际部署并通过 liveness/readiness |
| 3 Supabase DB/Auth | schema、受限角色、TLS、ES256、指定账户绑定与服务层 CRUD 已验证；双真实账号/浏览器尚未验收 |
| 4 私有存储 | S3 兼容性拒绝；专用 REST 适配器、跨部署读回及 Production/Preview 激活已完成 |
| 5 Sandbox 求解 | LF 快照、真实监管、租约联动与结果发布已通过；独立 VM 冷却栅栏已加入 |
| 6 Queues/outbox/恢复/预算 | 私有 push、Cron、完整云端结果及重复提交通过；函数强制中断后的完整远程恢复仍待验收 |
| 7 前后端与反馈 | 云端分析 readiness 真实返回 200，前端协议及提示已更新；受邀用户真实登录仍待验收 |
| 8 双环境完整演示 | 云端固定合成算例和 Windows 2D/3D 浏览器回归通过；云端受邀帐号登录、双帐号及远程中断恢复仍待验收，Production 分析未开放 |

存储探针源码在 [backend/deploy/storage_probe.py](../backend/deploy/storage_probe.py)，锁定依赖导出在同目录。Git 分支 `codex/storage-compatibility-probe` 用正常非主分支触发 Preview，返回元数据的 target 为 null，未替换 Production。探针需专用 `FEA_CLOUD_PROBE_TOKEN`，只返回稳定状态码和校验结果，不返回凭据或签名 URL。

## 迁移与回滚

新 schema 的完整离线 SQL 位于 [backend/deploy/fea-schema.sql](../backend/deploy/fea-schema.sql)，仅适用于 `fea` schema 不存在的新目标；首次远程应用前执行了不存在检查。不要在已有 FEA schema 重放该文件。后续 schema 变更使用现有 Alembic 迁移。托管环境函数加固见 [backend/deploy/cloud-hardening.sql](../backend/deploy/cloud-hardening.sql)。

两个 Vercel 项目均由 GitHub `main` 自动构建，非主分支生成 Preview。回退应用时在 Vercel 选择已验证的旧部署；保留 schema、身份绑定、任务与结果。不要通过删除共享 Supabase 项目或回放完整初始化 SQL 回滚。Production 分析仍关闭；Preview 两个已投递合成任务均已终态结算，独立 VM 栅栏已释放。

暂停时先将 `fea.cloud_control.accepting` 设为 false，阻止新入队但保留现有任务完成能力。需要关闭执行时同时设置后端 `FEA_CLOUD_ANALYSIS_ENABLED=false` 和 `FEA_SOLVER_ALLOWLIST=[]` 后重新部署；补偿仍负责回收和超期结算，不清除 outbox 或预算账本。恢复前先检查快照到期和 readiness。当前快照约七天后到期，不能把这一份快照当作永久发行物。

Vercel 当日 billing API 返回 `costs_not_found`，因此没有把它解释为零费用或精确免费额度余额。上述 CPU、内存和耗时是实际进程/任务观测，不冒充平台账单；Sandbox 快照存储及函数额度仍需在目标团队 Dashboard 复核。
