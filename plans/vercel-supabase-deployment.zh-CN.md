> 2026-11-22 费用政策覆盖本文原有的云端启用步骤：Actions 禁用，测试仅本地，Vercel 自动部署/Queues/Sandbox/FEA Cron 关闭。不要执行旧的启用或服务器验收指令。当前状态见 [费用控制说明](../docs/FREE-TIER-POLICY.zh-CN.md)。

# FEA Core 的 Vercel 和 Supabase 部署改造计划

同一个仓库提供两种运行方式。Windows 继续用已有的 FastAPI、Worker、Scheduler 和本地安装配置。Vercel 上由 FastAPI 接收请求，Vercel Queues 在有新分析时触发 Python 消费函数，消费函数为该次求解启动一个临时 Vercel Sandbox。云端数据库选 Supabase Free PostgreSQL，登录沿用 Supabase Auth，结果文件使用 Supabase 的私有对象存储。首版用受邀账户跑 `native-2d` 的线弹性静力算例。

## 运行方式与自动选择

| 运行环境 | 自动选择 | 数据和任务 |
| --- | --- | --- |
| 现有 Windows 安装 | 当前 Windows Worker，继续由 `Start-Local.ps1` 或 `fea worker`、`fea scheduler` 启动 | 读取原安装配置，默认继续用本地 PostgreSQL 和私有文件目录 |
| Vercel Preview 或 Production | Vercel 原生 Python Functions + Queues + Sandbox | Supabase Free PostgreSQL 保存模型、任务、租约和结果索引，私有桶保存文件 |
| 其他主机或环境识别不完整 | 按已支持的配置提供建模功能，求解能力显示不可用 | 保留已配置的数据库连接和角色校验，显式报告分析不可用的原因 |

环境判断以服务端为准。配置优先级建议为显式模式设置、可信的 Vercel 系统环境、原生 Windows、仅建模。Vercel 自动模式要求 `VERCEL=1` 且 `VERCEL_ENV` 为 `preview` 或 `production`，部署项目启用系统环境变量。云端识别成功后，缺少云端凭据或依赖时返回清晰的配置错误。`vercel dev` 单独通过显式配置或测试注入验证。执行模式和现有 `FEA_PROFILE` 的身份配置分别解析。云端配置要求 `FEA_PROFILE=cloud`，现有 Windows 安装沿用原有配置。 [Vercel 系统环境变量](https://vercel.com/docs/environment-variables/system-environment-variables) · [当前运行手册](../backend/docs/runtime.md)

一次云端分析的路径是「浏览器提交 → FastAPI 保存任务及待投递记录 → Vercel 队列触发消费函数 → PostgreSQL 按任务 ID 领取并续租 → Sandbox 执行 Python 求解器 → 消费函数验证和发布结果 → 浏览器凭任务 ID 查询」。数据库事务负责状态、权限和计费记录，队列传递触发信号。API 与消费函数可以在空闲时停止运行，Sandbox 随单次任务销毁。 [Vercel FastAPI](https://vercel.com/docs/frameworks/backend/fastapi) · [Python Queues](https://vercel.com/kb/guide/python-and-vercel-queues) · [Sandbox](https://vercel.com/docs/sandbox)

本计划将 Supabase Free 用作云端数据库，Windows 现有数据库和数据目录继续照常使用。两端共用源码，分别使用自己的安装配置和数据库。云端首个工作区用合成数据，后续按引擎逐项验收并扩大范围。 [Supabase Free 配额](https://supabase.com/pricing)

## 如何使用这些 prompts

在仓库根目录按顺序提交，每次只执行一个步骤。建议每步保留独立提交或差异，验收通过后再进入下一步。将下方共用要求与对应步骤的代码块一起交给 Codex。在测试、凭据或外部资源缺失时，执行该步可在本地完成的工作，并明确列出尚待实测的项目。

```text
在 FEA-Core 仓库执行本次指定步骤。先读相关 AGENTS.md、当前源码和已有测试，再做最小可验证改动。现有 Windows 本地安装及其支持的引擎、命令、任务协议、数据和默认配置须继续工作。保持算例的冻结计划、数据哈希、数值容差、质量校验和权限边界。优先复用现有接口和测试。每步回报实际修改的文件、运行命令、通过与未运行的检查、兼容部署或回滚要求。真实凭据只从受控环境读取，输出使用脱敏值。远程操作只使用为本次验证提供的独立免费测试项目，保留现有域名、正式环境和有数据的数据库。
```

## 第 1 步 建立 Windows 回归基线和运行模式解析

```text
仅实现运行方式识别和 Windows 回归基线。检查 backend/src/fea_backend/config.py、runtime/control.py、runtime/health.py、workers/__main__.py、backend/pyproject.toml 以及根目录 Start-Local.ps1 / Stop-Local.ps1。先记录现有 CLI、Windows 本地启动和 Worker 的关键回归测试。新增单一服务端运行模式解析点，与 FEA_PROFILE 的鉴权含义独立。新增设置默认 auto，支持显式选择用于运营和测试。auto 在可信 VERCEL=1 且 VERCEL_ENV 为 preview 或 production 时识别 Vercel，在原生 Windows 选择现有 Worker 路径，在其他主机按既有端点行为提供仅建模能力或拒绝启动分析。测试 Windows 默认、Vercel Preview 和 Production、vercel dev、未知 Linux、显式配置和不匹配情况。Vercel SDK 只在云端路径加载。旧 Windows 安装的 .env 无需新增变量，已有的 --once、Job Object、心跳和资源上限照常工作。
```

**通过条件**　旧 Windows 配置可启动现有 Worker。三类环境有可重复的识别测试。诊断能说明选中的模式，且输出不含凭据。 [当前配置](../backend/src/fea_backend/config.py) · [Windows Worker 入口](../backend/src/fea_backend/workers/__main__.py)

## 第 2 步 添加 Vercel 的 FastAPI 入口

```text
仅实现 Vercel HTTP 部署入口。以 backend 为 Vercel 后端项目根目录，添加可被 FastAPI 框架识别的 main.py，导出 create_app() 生成的 ASGI app。复用现有 /api/v1、鉴权和应用生命周期，保留 fea serve 作为 Windows 入口。按部署依赖验证 Python 3.12、锁文件、src 布局、迁移打包以及 NumPy、SciPy、psycopg 的 Linux 构建和冷启动。限制构建上下文到运行所需文件。Windows 的持久目录规则照旧，Vercel 临时目录仅用于单次工作。为云端的 hosts、CORS、环境变量和 DB 池提供配置示例。先用 modeling_only 验证 HTTP。配置缺失时报告明确的不可用组件。Vercel 的 HTTP 进程中不启动 worker 或 scheduler 循环。验证本地 ASGI 导入、/api/v1/health/live、受保护路由和浏览器预检请求，并记录实际构建证据。
```

**通过条件**　Vercel 预览可以加载真实 FastAPI 应用并响应 liveness。Windows 仍通过原命令启动。正式开通分析留到第 8 步。 [Vercel FastAPI 入口](https://vercel.com/docs/frameworks/backend/fastapi) · [应用工厂](../backend/src/fea_backend/api/app.py)

## 第 3 步 接入 Supabase Free PostgreSQL 和 Auth

```text
为新的 Supabase Free 测试项目实现一套可重复的云端初始化步骤。检查现有 Alembic 迁移和 identity/provisioning、identity/admin，识别 Supabase 托管角色权限差异。复用现有 fea schema、约束、RLS、队列权限和 OIDC 身份绑定。用独立运营凭据运行迁移与建角色，用两个受限数据库登录分别运行 API 和队列消费函数。已有 fea init 继续服务 Windows loopback，云端采用显式运营步骤。连接优先验收 TLS 下的 Supavisor session pooler 和小连接池，按连接能力选择直连供迁移使用。若 API 另行采用 transaction pooler，验证 psycopg 禁用自动预编译及事务范围内的 RLS 上下文后才启用。让 Supabase Auth 使用本项目支持的非对称 JWT 签名，并设置 issuer、audience、JWKS。通过运营路径把两个测试账户绑定到不同租户或项目。实测重复初始化、不同账号访问隔离、API 角色不具备队列管理权限、普通账户无法绕过 API 访问内部表。记录真正的托管权限失败和可验证的修正，保留原 Windows 初始化流程。
```

**通过条件**　Supabase Free 的真实连接能完成迁移及双账号 CRUD。跨租户读取、提交、事件和下载请求由现有授权规则拒绝。运营凭据仅用于初始化。Supabase 发布密钥可以出现在浏览器，数据库密码和服务端密钥只留在服务端。 [Supabase 连接方式](https://supabase.com/docs/guides/database/connecting-to-postgres) · [JWT 签名密钥](https://supabase.com/docs/guides/auth/signing-keys) · [本地初始化边界](../backend/src/fea_backend/runtime/bootstrap.py)

## 第 4 步 接入 Supabase 私有对象存储

```text
以 Supabase Free 的新私有桶接入 ArtifactStore。先用真实测试桶验证现有 S3ArtifactStore 的写入不覆盖、服务端 SHA-256 读取、Range GET、签名访问和删除。现有实现要求 ChecksumSHA256、ChecksumMode 和完整对象校验。兼容性通过时复用现有实现。若必须改造，则实现窄范围的 Supabase 存储适配器，保留 put_new、head、open_range、read_verified_range、delete 的语义，针对首版小文件用有上限的安全读回核验内容，保持已验证对象身份与结果分片哈希。先验证覆盖竞争、损坏数据和部分写入失败的行为。使用服务端生成的对象名、私有桶和短期授权。现有 Windows 本地文件存储和标准 S3 实现照常使用。云端首版将内联请求限制在低于 Vercel 4.5 MB 的范围，例如从 1 MiB 应用上限起测，返回明确的超限错误，并保留按页读取结果。平台兼容性或校验未通过时只开放建模，标注缺失的能力。
```

**通过条件**　Vercel 的不同函数实例可读写同一份合成结果，越权或未授权下载失败，篡改、重复写入和超限都能复现并拒绝。 [存储接口](../backend/src/fea_backend/application/ports/artifacts.py) · [现有 S3 实现](../backend/src/fea_backend/infrastructure/artifacts/s3.py) · [Supabase S3 兼容表](https://supabase.com/docs/guides/storage/s3/compatibility) · [Vercel Functions 限制](https://vercel.com/docs/functions/limitations)

## 第 5 步 让同一个求解器支持 Sandbox 单次执行

```text
在现有 Worker 到数值子进程的边界增加最小可注入执行接口。Windows 默认实现仍调用现有 run_process / WindowsJob，保留实际进程树、取消、超时、CPU、内存、输出和失败码语义。新增 Vercel Sandbox 执行实现，只启用经过声明的 native-2d 静力算例，复用已有的 fea_backend.workers.child、冻结数据格式和结果校验流程。用与当前发行物兼容的 Python 3.12 和锁定依赖构建可复用快照，记录 wheel 及快照标识、引擎版本和哈希。快照只包含代码和依赖。每次建立独立短生命周期 Sandbox，传入限定大小的冻结输入，通过内部固定命令运行，限制出网并且不传数据库、存储或 Vercel 管理凭据。父端保留任务续租、取消和结果发布权限。在读取输出时验证清单、哈希、文件类型和字节数，收尾时关闭实例，使用独立 Sandbox 超时处理函数被终止的情况。按云端实际可测能力落实 CPU、内存、日志和输出限额，超出支持范围的计划明确拒绝。真实测试成功、取消、超时、错误退出和进程清理，并跑 Windows Job Object 回归。
```

**通过条件**　同一冻结的 `native-2d` 悬臂梁分别走 Windows 子进程和真实 Sandbox，位移、反力和质量校验满足原算例标准。收集 Sandbox 冷启动和 CPU 用量。 [数值子进程](../backend/src/fea_backend/workers/child.py) · [Windows 进程监控](../backend/src/fea_backend/workers/monitor/process.py) · [Sandbox Python SDK](https://vercel.com/changelog/vercel-sandbox-python-sdk-1-0-is-now-available) · [快照](https://vercel.com/docs/sandbox/concepts/snapshots)

## 第 6 步 接通按任务投递、恢复和费用上限

```text
保留现有 POST /api/v1/projects/{project_id}/analysis-jobs 的 202、Idempotency-Key、Location 和作业状态协议。云端提交在同一数据库事务写入任务和待投递记录，数据库提交后限时尝试投递 Vercel Queues。复用现有 PostgreSQL 作业状态、事务锁、预算和租约栅栏，增加按 job_id 领取的有界入口。队列消息携带 job_id 和投递代次，消费者用数据库时钟和租约状态校验，重复消息不产生第二份结果或预算扣减。已完成、已取消或明确不可重试的任务终止消费，临时失败按期限和次数重试。区分同一代次的重复投递和租约回收后的新一代投递，避免把合法恢复误去重。使用 Python Queues SDK 文档规定的订阅配置，并实测私有 push 触发。补偿入口通过独立服务端鉴权供 Supabase Cron 调用，幂等扫描漏投和过期任务，不替代现有 Windows Scheduler。待投递表使用云端附加迁移或等效兼容方案，确保新版本 Windows 启动不要求云端表。首版配置单并发、每账号与全站每日上限、最大重试、DOF/运行时间/输入输出上限，拒绝未验收分析类型。验证提交后发消息失败、重复投递、实例超时、错误代次、取消后迟到结果和旧持有者无法发布。Windows 继续从数据库轮询，保留原提交时序。
```

**通过条件**　HTTP 响应无需等求解结束。丢失通知可恢复，重复投递与旧租约无法重复发布或结算。只访问页面时没有 Sandbox 创建记录。 [现有提交接口](../backend/src/fea_backend/api/jobs.py) · [数据库队列](../backend/src/fea_backend/infrastructure/db/queue.py) · [Python Queues 和事务待投递记录](https://vercel.com/kb/guide/python-and-vercel-queues) · [Supabase Cron](https://supabase.com/docs/guides/cron)

## 第 7 步 配置前后端、就绪检查和用户反馈

```text
配置现有 Vite 前端连接 Vercel 后端。前端继续使用 frontend 根目录，后端为独立的 backend 项目。复用 VITE_FEA_PROFILE=cloud、VITE_FEA_PROJECT_PROVIDER=api、VITE_FEA_API_URL、VITE_FEA_TENANT_ID 和 Supabase 公开配置。为稳定的演示 URL 显式配置 HTTPS CORS 和 hosts，核实 Preview 部署保护不会阻挡受邀浏览器请求或补偿调用。保留现有保存并分析和刷新后查询，首版用已有的授权轮询处理状态，现有 Windows SSE 行为照常。按运行模式报告 readiness。Windows 保留实际 Worker/Scheduler 心跳，Vercel 检查数据库、迁移、权限、对象存储、订阅配置及可用快照的运维证据。只有消费函数领取到新分析任务时才创建 Sandbox。后端能力决定云端可以选择的分析类型。用清楚的反馈处理 Supabase 暂停、分析额度用完、输入过大、未知提交结果和暂时不可用，保留幂等重试并限制轮询频率。新增日志仅记录 job_id、attempt_id、阶段、耗时和稳定错误码。
```

**通过条件**　受邀用户可以登录、保存模型、提交任务并在刷新后继续查看。数据库暂停和额度用完时能看懂状态。Windows 原界面继续工作。 [云端前端配置与事件恢复](../backend/docs/clients.md) · [当前 readiness](../backend/src/fea_backend/runtime/health.py) · [Supabase 暂停与恢复](https://supabase.com/docs/guides/platform/free-project-pausing)

## 第 8 步 完成双环境验收并发布演示

```text
在确认提供的是独立测试环境后，用 Vercel Hobby 和 Supabase Free 完成实际演示验收。Windows 使用既有 CLI、默认配置、独立可丢弃 PostgreSQL 的真实 Worker 路径，验证安装启动、保存、分析、取消、失败恢复与关闭。云端用受邀帐号从浏览器提交同一 native-2d 悬臂梁，再刷新、查询位移与反力、下载产物并核验 SHA-256。对照独立解析值和既有容差。执行跨租户、重复提交、取消、投递失败、租约回收、超时、结果篡改、存储拒绝和数据库恢复的关键检查。记录首次页面响应、首次分析提交确认、队列等待、Sandbox 冷启动、求解及总用时，记录实际函数与 Sandbox 免费额度消耗。在演示环境验证暂停分析入口和回滚到上一 Vercel 部署。采用可关闭的云端分析开关，发生回滚时保留任务和结果，让旧投递处理或由补偿流程结算。提交简明部署与演示手册，列明 Dashboard 所需的免费项目设置、环境变量名称、快照、迁移和回滚，提供脱敏的实测证据。只有通过真实云端测试后再开放演示访问。
```

**通过条件**　真实 Windows 与 Vercel 两条路径都能给出正确的悬臂梁结果。云端失败可以恢复或明确结算，刷新和重复提交行为可验证。数值、部署、免费额度分别有实测记录。 [2D 悬臂梁与解析参考](../backend/examples/native/README.md) · [Windows 安装手册](../backend/docs/runtime.md)

## 后续扩展 Prompt

按实际反馈逐项开启云端能力。Windows 上既有引擎照常使用。Vercel Hobby 的 Sandbox 有独立免费额度，超额后会暂停创建新实例。当前 Hobby 适用个人或非商业用途，Supabase Free 项目低活跃约一周可能暂停，手册应有演示前恢复步骤。 [Sandbox 定价](https://vercel.com/docs/sandbox/pricing) · [Vercel 使用条款](https://vercel.com/legal/terms) · [Supabase 定价](https://supabase.com/pricing)

```text
本次只扩展一个明确指定的云端分析类型或数据规模。复用已经通过的 Windows 和 Vercel 基线，为该类型补齐对应的数值入口、冻结任务依赖、资源上限和结果发布路径。使用该类型的独立解析或参照数据，实测权限、取消、超时、失败结算和成本。根据 Vercel 函数、Sandbox 和对象存储的实测上限确定允许范围，再更新云端能力和部署手册。超出当前免费环境承载范围的输入继续在 Windows 路径运行。
```
