# FEA-Core 免费部署与功能需求差异评估

> 本文保留评估时的基线与差异。后续实施状态见 [费用控制记录](FREE-TIER-POLICY.zh-CN.md)，每次操作必须遵守 [免费运行操作规范](FREE-TIER-OPERATIONS.zh-CN.md)。以下“尚未实施”描述的是评估时状态，不能替代当前实施记录。

评估日期：2026-11-22（Pacific/Auckland）。代码基线：`b9e68e6`。本报告基于自有源码、原部署计划、平台管理配置和只读容量统计；没有向线上应用发送测试请求，没有启动任务或部署。平台额度按本日官方资料核对。

**结论：建模、登录、保存小模型、查看已有结果适合小规模免费部署；完整求解功能不能以当前配置全部搬到云端。零新增账单应靠固定免费套餐、禁用付费资源和拒绝升级实现；频次、容量限制用于防止免费服务被暂停。两种控制不能混为一谈。**

下文的“建议”不是已经生效的环境变量或平台预算。禁止付费服务、Actions 禁用、仅本地自动测试和手动部署边界继续有效；不会因为某服务有免费额度而自动恢复云计算。

## 1. 套餐、实际资源与核验边界

| 范围 | 已核对状态 | 解释 |
| --- | --- | --- |
| GitHub | 私有仓库约 43.8 MiB；Actions 禁用，无排队/运行任务；Actions artifacts=0、cache=0；未跟踪 Git LFS 文件 | 用户说明账号为 Free；未独立取得套餐、付款方式、账户预算及本月累计账单 |
| Vercel 前端 | 团队 Hobby；Vite 静态站；Git 自动部署关闭，Ignored Build Step=`exit 0`，新 Preview 构建关闭 | Production 保留；项目元数据出现 Fluid 设置，不代表静态页面实际在运行后端函数 |
| Vercel 后端 | 同一 Hobby 团队；FastAPI，Tokyo `hnd1`；API 池 1、overflow 0；云分析关闭、solver allowlist 为空 | 两个项目共享团队额度，不能各自使用一整份免费配额；没有新增部署 |
| Supabase | 组织 Free；复用项目 `lokiupxjwajjrpafcweu`；专用 `fea` schema 和私有桶 `fea-core-artifacts` | 原项目还有其他应用的数据，不能只看 FEA 用量或修改全局 Auth 来控制 FEA |
| Supabase 当前容量 | 整库 15,005,363 bytes（约 14.31 MiB）；FEA 表和索引约 1.34 MiB；FEA 私有桶 4 个对象、25,685 bytes（约 25.1 KiB） | 当前容量很小，没有为了容量立即删除业务数据的理由；统计不是月度带宽或账单 |
| FEA 后台 | 专用 Cron 任务数 0；`cloud_control.accepting=false`；非终态任务 0；两个旧求解快照已删除 | 保留其他应用的 Cron、数据库、Auth；删除快照不撤销已发生的用量，也不能假定会重置 lifetime 配额 |

本月的 Vercel CPU、内存时、流量、请求数，Supabase 出站流量/MAU，以及 GitHub 已累计费用没有取得完整账单数据。**本报告能确认配置风险与当前容量，不能据此证明本月账单为零或剩余额度充足。** 平台控制台 Usage/Billing 才是结算依据，其他项目也要计入。

上一轮提交的代码硬锁和主分析轮询限制尚未部署；线上已经实施的是平台设置关闭、环境变量关闭以及数据库专用准入关闭。不要把仓库代码保护误认为已经在所有旧部署运行。

## 2. 功能需求与免费目标的差异

| 需求 | 免费部署适配性 | 当前差异与处理 |
| --- | --- | --- |
| 浏览器 2D/3D 建模、编辑与本地文件操作 | 高，主要消耗用户电脑资源和静态文件流量 | 保留；按需加载大组件，不增加 SSR 或云端渲染 |
| 登录、项目管理、保存模型 | 高，受数据库、请求和 Auth 限额约束 | 小规模受邀使用；保存频率、项目/修订总量需要准入限制；Auth 用户仍需独立 FEA 权限绑定 |
| 查看已有结果、下载已有文件 | 高，但可能消耗最多的存储出站流量 | 保留权限与 SHA-256 校验；合并重复读取和限制下载频次 |
| 新建 CSV/结果导出 | 部分导出是后台任务，不能视为纯浏览器下载 | 后台关闭时应拒绝新建依赖 Worker 的导出；已生成文件继续下载。当前存在排队和持续查询风险，见第 5 节 |
| 原部署计划的 native-2d 线弹性静力求解 | 技术上可使用 Hobby 免费 Sandbox/Queues，小规模且不保证持续可用 | 当前按仓库政策硬锁关闭；若以后调整政策，须先完成额度准入和人工验收，再显式手动部署 |
| Windows 完整求解、多引擎、模态/频谱/时程/非线性等 | 适合保留本地执行，不能等同于当前云端支持范围 | 旧云路径仅允许经审阅的 native-2d 静力小算例；不能让所有按钮直接提交云端任务 |
| 云端提交后由用户电脑求解，再同步结果 | 可作为未来架构，降低云 CPU 消耗 | 目前不是开箱即用；需要安全的本地代理、作用域凭据、计划/引擎版本一致性与结果上传协议，不能直接承诺现有 Worker 接上云库即可 |
| 持续在线、自动恢复、自动备份、公开注册 | 免费目标存在可用性差距 | Supabase Free 可能因不活跃暂停；不能用定时保活规避，也不能把付费 SLA、备份或邮件能力当作免费默认功能 |

原计划要求“独立测试项目”和多项真实服务器验收，实际使用的是有其他业务的复用项目，而用户现已禁止服务器自动测试。以后只运行独立本地数据库的测试，托管端只由用户人工验证；不得重复旧计划中的云端压测、故障注入或合成算例。

## 3. 四处的费用边界

### 3.1 GitHub

正常私有 Git 仓库托管、提交、推送源码不消耗 Actions 计算额度。本仓库的本地回归测试代码可以保留，问题在于云端自动执行，不在于文件名含 test。

当前官方表格将 Free 的共享计算额度表示为 **12 USD/月的 included compute**，不是可支付余额；artifact 为 500 MB，与 Packages 共享，cache 另有每仓库 10 GB。不同 runner 的单位成本不同，不应固定套用旧的“每月 2,000 分钟”解释所有系统。付款方式和预算允许时，超额计算/存储可能收费；清理只停止后续累积，不能撤销此前用量。[GitHub Actions 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

| 操作 | 分类 | 控制 |
| --- | --- | --- |
| 普通 Git push/pull、源码和本地测试 | 免费可保留 | 不提交依赖目录、生成结果、凭据、数据库备份或大型二进制 |
| Actions、workflow_dispatch、定时 CI、云端测试 | 用户明确禁止，即使仍有免费额度 | 维持仓库 Actions disabled；唯一 `backend.yml` 已删除；不能创建替代 workflow 或改用远程测试服务 |
| Actions 超额、扩大 cache 额度、付费 runner、付费自动代码审查 | 可能进入收费路径 | 不启用；账户层计量产品预算设为额外支出 0，并启用达到预算停止使用，实际账户预算尚未核验 |
| LFS、Packages、Codespaces | 自带额度但另有独立计量/超额风险；当前应用不需要 | 不新增使用，不购买容量，不因 Actions 关闭改到 Codespaces 跑测试 |

GitHub 预算必须勾选停止使用，只有告警不等于阻止支出。[预算设置](https://docs.github.com/en/billing/how-tos/set-up-budgets) LFS 也有独立超额行为，预算删除可能解除支出上限；当前无 LFS，保持不引入。[LFS 计费](https://docs.github.com/en/billing/concepts/product-billing/git-lfs)

### 3.2 Vercel 前端

前端为 Vite 静态应用，主要使用 CDN 请求和传输，没有使用 Next.js SSR 或图片优化服务。Hobby 当前包含每月 100 GB Fast Data Transfer、10 GB Fast Origin Transfer、100 万 CDN 请求；团队其他项目共用。Hobby 一般超限暂停相关功能，不是自动转为 Pro 超额账单；Hobby 不提供 Pro 的 Spend Management 配置。[Hobby 配额与超限规则](https://vercel.com/docs/plans/hobby)

| 操作 | 分类 | 合理控制 |
| --- | --- | --- |
| 加载网页、JS、CSS、PDF worker、3D 组件 | 免费但耗流量/请求 | FEA 初始预算：20 GB/月静态传输、20 万 CDN 请求/月；这是自定预算，不是平台自动硬限制 |
| 手动发布静态站 | 免费套餐可用，但本仓库要求明确手动部署授权 | Git 自动部署继续关闭；建议合并改动后发布，每天最多 2 次、每周最多 10 次；不为每次 push 创建 Preview |
| 大文件或重复刷新 | 可能耗尽免费额度 | 哈希 assets 使用长缓存，HTML 必须重新验证；PDF/3D 按需加载；不把模型/结果嵌进公开静态目录 |
| Pro、付费构建机器/加速、额外付费分析、日志外发、购买域名或 Marketplace 服务 | 直接费用或独立收费服务 | 禁止；保留基础构建和现有免费 `vercel.app` 域名，不自动开试用或自动续费 |

本地 dist 的 gzip 估算中，PDF worker 约 393 KiB，入口 JS 约 315 KiB，另有 3D/标注组件。它们未必全部首屏加载，估算也不是 CDN 实际压缩用量；应以模块分包和浏览器人工观察决定优化，不需要线上性能测试。

重要的是页面引发的 API 调用也要计入后端：标签页闲置时每秒查询造成的后端用量，通常比静态资源更值得优先治理。

### 3.3 Vercel 后端

Hobby 当前函数免费额度为 4 CPU 小时/月、360 GB-hours 内存时/月、100 万次调用/月；包括 API 请求及队列触发函数，不能只计算求解子进程。I/O 等待仍可能占用内存时。平台当前 Fluid 函数最大可达 300 秒，**这不是推荐把每个 API 请求运行 300 秒**。[Hobby 函数配额](https://vercel.com/docs/plans/hobby)

| 操作 | 分类 | 合理控制 |
| --- | --- | --- |
| JWT 验证、项目/模型 CRUD、分页结果查询 | 免费但使用函数/数据库额度 | 初始 FEA 总预算 100,000 次 API 调用/月、3,000 次/日；CPU 1 小时/月、内存时 90 GB-hours/月；API 请求超时目标 30 秒 |
| 轮询、SSE、频繁下载 | 免费但容易放大用量 | 所有云端轮询统一至少 5 秒间隔、最多 120 秒；后台页暂停；终态/卸载取消；默认不用云端长 SSE |
| Supabase 文件代理/分片读取 | 同时消耗 Supabase 出站和 Vercel 处理/传输 | 单文件 1 MiB；合并同一请求内读取、保持完整哈希验证；结果分页；禁止后台预取全部结果 |
| Vercel Sandbox、Queues | 有 Hobby 免费额度，不应标记为必然收费 | 目前因仓库政策仍关闭；条件性方案见第 6 节，不能通过环境变量绕过代码锁 |
| AWS 默认 S3、外部云主机/GPU、付费 AI/API、付费日志/队列 | 账单在外部平台，Vercel 免费不保护它们 | 禁止外部默认 S3 端点及新增付费服务；源码扫描未发现已接入付费 AI、支付或收费遥测 API |

使用 Supabase 的 S3 兼容接口不等于创建了 AWS S3 账户；费用归属取决于实际服务端点，不取决于变量名是否含 AWS。当前实际使用的是 Supabase REST 私有桶适配器，残留 S3 变量不能被解释为已启用 AWS 存储。

API 初始速率建议：每身份读 30 次/分钟、写 6 次/分钟、重文件读取 6 次/分钟；全 FEA 读 120 次/分钟，突发额度有界。月/日次数与速率都需计量；不能拿每进程的并发锁冒充全局频次限制。未认证攻击和被拒绝请求本身仍可能产生函数调用，应用限流不能保证公开 API 不会耗尽平台额度；免费套餐拒绝超额收费是最后的费用边界。

### 3.4 Supabase

Free 当前数据库上限为每项目 500 MB；文件存储 1 GB、每月 50,000 MAU 等包含用量需按组织及其项目合计核对，不能给 FEA 每个项目各分配一整份。最多两个活跃 Free 项目，项目不活跃一周可能暂停。**Unlimited API requests 不是无限 CPU、连接、流量或数据库空间**。[Supabase Free 配额](https://supabase.com/pricing)、[组织计费与额度作用域](https://supabase.com/docs/guides/platform/billing-on-supabase)

组织出站流量的免费配额分成 5 GB uncached 与 5 GB cached，不能把当前私有对象 API 请求全部按 10 GB 通用流量估算；数据库查询、文件、Auth 等都可能计入流量。[出站流量说明](https://supabase.com/docs/guides/platform/manage-your-usage/egress)

| 操作 | 分类 | 合理控制 |
| --- | --- | --- |
| 数据库、Auth、私有桶小文件 | 免费可用，容量和月额度有限 | 保留 FEA 隔离/RLS、JWT 和服务端密钥边界；FEA 预算应给同项目其他业务留余量 |
| 新版本保存、草稿、事件和任务记录 | 免费但持续积累空间 | 只在内容变化时保存修订；建议账户最多 10 个活跃项目、每月 200 个新修订、全 FEA 每月 500 个新修订；这些准入尚未实现，不能仅靠日期清理 |
| 私有文件和结果下载 | 免费但出站可能先超额 | FEA 单对象 1 MiB；初始文件总量预算 200 MiB，uncached 出站预算 1.5 GB/月；超预算停止新导出/批量下载，不购买流量 |
| API 数据库连接 | 免费但共享小实例资源 | 维持 pool_size=1、max_overflow=0，API/Worker 受限角色各 CONNECTION LIMIT 5；避免全局高并发和长事务 |
| 默认 Auth 邮件 | 仅适合小规模开发用途，不等于任意用户免费邮件 | 默认仅向组织团队地址发送，当前最多 2 封/小时，不能据 50,000 MAU 承诺公开注册或重置密码服务；未读取当前 SMTP 凭据或全局配置 |
| Cron、Realtime、Edge Functions | 部分能力有免费额度，但当前 FEA 不依赖它们 | 专用 FEA Cron 继续关闭；不要新增定时保活、Realtime 订阅或 Edge Function 替代测试；不能影响其他应用已有资源 |
| 升级 Pro、付费计算、IPv4、PITR、只读副本、数据库分支、付费自定义域名/日志外发/电话短信 | 明确付费或需另行计价 | 禁止。Free 超限时停用受影响功能并人工处理，不自动升级 |

Free 本身不收取用量费；Pro 的 Spend Cap 不适用于 Free，也不覆盖计算、分支、IPv4、PITR 等所有费用。**不能为了“开启 Spend Cap”升级 Pro，然后声称还是免费。**[Supabase 成本控制](https://supabase.com/docs/guides/platform/cost-control)

默认邮件的具体限制依据：[Supabase SMTP](https://supabase.com/docs/guides/auth/auth-smtp)。FEA 应以受邀账户为当前使用方式；已有账号可继续登录。需要公开注册时，应另行设计有硬免费边界的邮件/OAuth 方案与 FEA 权限绑定；不能为了 FEA 改动共享项目的全局 Auth，也不能让每个注册用户自动取得现有租户权限。

## 4. 推荐配置与状态

### 4.1 保持的现有控制

以下键已经存在；表中的“线上”依据管理面读取，不包含密钥值。设置环境变量不等于所有旧部署自动载入新值，代码部署仍需用户明确要求。

| 配置 | 值 | 状态 |
| --- | --- | --- |
| GitHub Actions | disabled | 仓库级已生效；无 workflow |
| 两项目 Git deployment | disabled | 平台已关；两份 vercel.json 已提交 |
| Ignored Build Step / Preview | `exit 0` / 新 Preview disabled | 平台已设；保留当前 Production |
| `FEA_CLOUD_ANALYSIS_ENABLED` | `false` | 平台环境已设；新代码同时硬拒绝 true |
| `FEA_SOLVER_ALLOWLIST` | `[]` | 平台环境已设；新代码拒绝 Vercel 非空列表 |
| `FEA_API_DATABASE_POOL_SIZE` | `1` | 平台环境已设 |
| `FEA_API_DATABASE_MAX_OVERFLOW` | `0` | 平台环境已设 |
| `FEA_MAX_INPUT_BYTES` | `1048576` | 平台环境已设；仅源模型上限，非整个 HTTP 上限 |
| `FEA_ARTIFACT_BACKEND` / `FEA_ARTIFACT_MAX_BYTES` | `supabase` / `1048576` | 平台环境已设；私有桶也是单文件 1 MiB |
| `FEA_ANALYSIS_WALL_TIME_SECONDS` / `FEA_ANALYSIS_MEMORY_MIB` / `FEA_ANALYSIS_MAX_DOFS` | `30` / `512` / `300` | 保留的资源上限；不意味着分析已启用，也不是整个 VM 的 CPU/内存额度 |
| FEA Cron / `cloud_control.accepting` | 无任务 / `false` | 数据库专用控制已生效 |

### 4.2 建议但尚未实施的配置

| 项目 | 初始建议 | 落地位置/限制 |
| --- | --- | --- |
| 每进程请求并发 | `FEA_API_MAX_REQUESTS=8` | 已有配置名，但本次未改线上值；不是每分钟请求数 |
| SSE 防御性上限 | `FEA_API_MAX_STREAMS=2`、`FEA_API_STREAMS_PER_IDENTITY=1` | 已有配置名；云端 UI 不应主动建立 SSE；服务端仍需按模式禁用不需要的流 |
| 请求体总量 | 2 MiB，同时源模型 ≤1 MiB | 需要把云端 body middleware 和 Settings 接通；整个 JSON 编码后的包也必须满足 2 MiB，不能保证任意 1 MiB 源文件包装后均可接收 |
| API 超时 | 30 秒，普通 CRUD 尽量短事务 | 后端 Vercel 函数配置需明确设置；与 30 秒求解子进程限制不同 |
| 云轮询 | ≥5 秒，≤120 秒；后台页停止 | 统一主分析与三个派生任务面板；支持手动刷新和卸载取消 |
| 数据库预算 | FEA 表/索引 150 MiB；全项目 350 MiB 告警、400 MiB 拒绝 FEA 新增大写入 | 应用准入和人工看板，不能强行清理其他应用；使用 MiB 为保守自定阈值，不是官方 500 MB 单位换算 |
| 对象存储预算 | FEA 200 MiB；全组织 700 MiB 告警、800 MiB 拒绝 FEA 新上传 | 单文件限制不等于桶总量限制，需要新增聚合准入并考虑并发预留 |
| 请求和传输预算 | 第 3 节的 FEA 日/月预算；50% 提醒、70% 处理、80% 停止可选重操作 | 不是可直接粘贴进 Vercel/Supabase 的万能 env；需计数、并发原子预留、监测/手动核对；其他应用用量高时下调 FEA 额度 |
| 保存策略 | 内容未变化不建新修订；未来 autosave 最快每 30 秒合并一次 | 当前显式保存可保留；不要每次拖动或每个键盘输入都写新修订 |
| 资源耗尽处理 | 新建重操作返回稳定错误和 Retry-After；保留登录、已有模型/结果读取 | 需按具体瓶颈区别处理；如果平台已经暂停，不能承诺读取仍可用；禁止自动购买容量 |

读取限流和月额度计数不能依赖单进程内存而声称全局有效。若使用现有 Postgres 做计数，应采用小规模原子计数/有界聚合，不引入收费 Redis，也不为预算监控开高频 Cron。频次/容量计数尚未开发前，这些数字只是运营规则，不能宣称已由程序强制执行。

## 5. 代码差异清单与优先级

路径均相对仓库根目录，行号以评估基线为准。

| 优先级 | 证据 | 差异与建议 |
| --- | --- | --- |
| P1 | `frontend/src/features/fea/shared/ResultExportPanel.tsx:62`、`SpectrumCSVControls.tsx:56`、`SpectrumWaitingControls.tsx:54` | 三处对未终结任务每 1 秒持续查询；改统一有界 5 秒轮询、120 秒截止、后台暂停。它们和 `URL.revokeObjectURL` 的 1 秒延迟不是同一问题，不能机械替换所有 1000 |
| P1 | `backend/src/fea_backend/application/result_queries/exports.py:70`、`spectrum_exports.py:53`、`infrastructure/db/jobs.py:274` | 派生任务可直接走普通队列提交，未统一经过云端 cloud_admit；Worker 关闭时仍可能创建排队任务/预留预算。需对所有依赖后台的任务统一能力准入，关停时在新任务/预留产生前拒绝；对已有幂等任务允许返回原状态 |
| P1 | `backend/src/fea_backend/api/app.py:217`、`api/body_limit.py:25` | middleware 默认 12 MiB，未传入云端 1 MiB 模型配置。源模型限制不等于传输限制；对云端明确限定编码后 HTTP 包大小，并保留本地兼容上限 |
| P1 | `backend/src/fea_backend/infrastructure/artifacts/supabase.py:154`、`:158` | head 和每次 Range 都完整下载文件以验证 SHA-256；多分片会放大出站。优先增加单次请求内、至多 1 MiB 的已校验对象复用及合并读取；不得通过跳过哈希或共享跨用户缓存省流量 |
| P1 | `backend/src/fea_backend/infrastructure/db/repositories.py:118`、`:186`；`backend/deploy/fea-schema.sql` 的 immutable revision 约束 | 删除项目/模型只置 deleted_at；不可变修订还有多份 JSON/二进制/索引。不能把“删除成功”说成“已经回收空间”；需要独立、安全的归档/候选清理设计 |
| P1 | `backend/src/fea_backend/runtime/lifecycle.py:53`、`infrastructure/backup/gc.py:13` | 现有 GC/backup 路径仅支持 local profile/files；不能直接对 Supabase 使用。新增云端工具需固定 FEA 范围、引用检查、dry-run、清单与显式应用，不能绕过不可变约束或全局删除 |
| P2 | `backend/src/fea_backend/api/limits.py:67`、`config.py:51` | 默认 64 是每实例并发，不是全局频次；多个函数实例还会增加 DB 连接。建议每实例 8，补充身份/租户/全局速率和容量计数；保留角色 connection limit 的硬边界 |
| P2 | `frontend/src/lib/backend/events.ts:39`、`:43`、`:51` | 主分析的 5 秒/120 秒仅在新代码 pollOnly 路径生效；每轮至少 job+event-history 两次请求，并可能拉多页。应按总请求数而非单个计时器计算，并限制整体分页/耗时 |
| P2 | `frontend/src/contexts/AuthContext.tsx:63` 与 FEA 身份绑定流程 | 注册 UI 不等于自动加入 FEA 工作区；应清楚显示受邀使用和权限状态，避免不断注册/发邮件重试；不能更改共享项目全局 Auth 以适配 FEA |
| P2 | `backend/src/fea_backend/domain/jobs.py:29` 与 `backend/deploy/cloud-queue.sql:45` | 本地 QueuePolicy 的 open_limit/时间预算不是云端免费总预算；已有 cloud_admit 只控制受支持 analysis 的日/月数量。未来重开必须覆盖全部后台类型、尝试次数、VM 生命周期、函数和存储出站 |

请求量示例（容量推算，不是线上压测）：一个未终结的 1 秒面板约 3,600 次/小时；5 个面板每天开 8 小时、30 天约 432 万次，已经超过 Hobby 函数月次数。主分析改成每 5 秒查询 job 和 event-history，2 分钟也约 48 次基础请求，另加初始请求/分页。重复读取 1 MiB 对象 1,000 次约产生 0.98 GiB 的对象内容传输，尚未算协议和其他数据。

## 6. 免费云求解的条件性容量方案（当前禁止启用）

Sandbox 当前 Hobby 有 5 CPU 小时/月、420 GB-hours/月、5,000 次创建/月、20 GB 传输/月；快照官方列为 **15 GB lifetime**。超额暂停创建，Hobby 不另收超额用量费。CPU 是多 vCPU 活跃时间合计，内存按分配量和存活时间计，不只看求解器 RSS；内存有最小计量增量。快照 lifetime 不能按每月可反复重置的容量理解。[Sandbox 配额与计量](https://vercel.com/docs/sandbox/pricing)

Queues Hobby 有 100 万 API operations；按 4 KiB 消息分块，部分带幂等/并发控制的操作计双倍单位，push 消费函数还独立消耗函数额度。默认 consumer 并发不是 1，需要明确限制。[Queues 计量](https://vercel.com/docs/queues/pricing)

如未来用户明确修改关闭政策，建议从以下上限开始，而不是恢复全部云端功能：

| 控制 | 建议 |
| --- | --- |
| 分析范围 | 仅 native-2d 线弹性静力，≤300 DOF；不开放模态/频谱/时程/非线性等后台类型 |
| 提交额度 | 保留已有每账户 2 次/UTC 日、全站 3 次/UTC 日、全站 30 次/UTC 月；幂等重复提交不重复计数；新增重试/创建总额 |
| 尝试/并发 | 最多 3 次尝试，所有尝试合计 ≤90 次/月；全站并发 1；同一 job 不允许重叠执行，租约 fencing、幂等和结果发布校验保留 |
| 子进程 | ≤30 秒、512 MiB、1 BLAS 线程、输入/单产物 ≤1 MiB；另限制全部产物总字节数，避免很多小对象绕过单文件上限 |
| Sandbox | 建议 1 vCPU、2 GB VM 内存，硬生命周期目标 75 秒，finally stop；不创建持久 drive、不公开端口、拒绝任意出网；不能只依赖 child 超时 |
| 整体预算 | FEA Sandbox CPU 先取 2 小时/月、内存时 30 GB-hours/月、创建 100 次/月（含构建/重试）；阈值到达即停新任务，不自动扩容 |
| 快照 | 固定发行版本复用；最多保留 2 个必要版本、目标 7 天过期；每次发行最多 1 次构建，绝不每任务建快照；先确认 lifetime 已用量和剩余额度 |
| 队列/补偿 | 小消息只放 job_id/代次；显式并发 1；重试有界、消息 TTL 有界。优先人工恢复，不恢复 2 分钟全天 Cron；Cron 即使免费也会不断产生函数/DB 请求 |

预算推算：30 次任务 × 3 次尝试 × 30 秒子进程约 0.75 CPU 小时，但没有涵盖 VM 初始化、父函数和失败清理。按每个 VM 最长 75 秒且全程单核忙估算约 1.875 CPU 小时；2 GB 内存按每次最多向上取到 2 分钟保守估算约 6 GB-hours，另加快照构建等开销。以上只是设计容量，**不是实际用量证明，也不是完整求解可用性的验收**。父函数 CPU/内存时、DB、Queues、文件读回都要另算。

当前不执行这份方案，不移除仓库代码锁、不创建 VM/快照、不恢复队列/Cron。历史快照已删除，重新使用需要显式政策调整、重新审阅和由用户完成必要的托管端人工验收。

## 7. 清理与运维：只清理应清理的内容

存储配额还会按周期内 GB-hours 计算，当前文件已减少不代表本期平均占用或历史出站立即归零。[存储用量计量](https://supabase.com/docs/guides/platform/manage-your-usage/storage-size)

不建立线上定时清理或保活任务。初期每周由维护人员人工看 Usage 和候选清单；每次发布前再检查一次。没有为了免费目标而删除正常项目或唯一结果的授权。

| 数据 | 建议保留/清理周期 | 安全边界 |
| --- | --- | --- |
| GitHub Actions artifacts/cache | 当前 0，维持 0 | 不为清理而运行 workflow；不重写 Git 历史回收几十 MiB 源码 |
| Vercel Preview 部署 | 建议仅保留当前、上一稳定版本和最多 3 个有效开发版本；过期 30 天列入候选 | 旧 21 个测试部署本次未删除，保留回滚能力；部署记录存在不等于持续跑计算；删除前确认无别名、无回滚/凭据依赖 |
| Sandbox、快照 | 当前不创建；未来短 VM 必须任务后停止，快照按第 6 节 | 不假定删除能返还历史用量或 lifetime 创建额度 |
| 未引用临时上传/失败产物 | 超过 24 小时列候选，测试孤儿产物超过 7 天列候选 | 必须限定 FEA 桶/数据库引用，排除活跃上传、重试、发布结果与保留项；先 dry-run，再明确应用 |
| 正常模型修订、软删除项目 | 不自动按年龄删除；软删除超过 30 天可列归档候选 | 先导出/校验本地备份，检查父子修订、冻结计划、任务、结果及审计引用；不能 DROP 不可变触发器来强删 |
| 已发布、唯一或固定保留的结果 | 默认保留 | 容量紧张先限制新写入，交由用户决定归档，不自动淘汰业务结果 |
| 任务/事件/幂等记录 | 临时测试数据 30 天后可候选；正常数据需定义审计/幂等窗口 | 不能删未终结任务、有效租约、待投递记录或仍需幂等恢复的记录；聚合计数不得无限增大 |
| 本地备份 | 建议每周及迁移前生成 FEA 专用备份，保留 4 周+3 个月归档 | 在本机执行，备份/恢复按作用域设计；不上传 GitHub 或公开桶、不复制其他应用/Auth 数据；不调用当前 local-only 备份命令处理云库 |

数据库 DELETE/VACUUM 也不保证物理文件立即缩小；常规回收主要用于内部重用，不能靠自动 VACUUM FULL、重建表或放松约束抢占共享业务资源。新的云端清理实现必须单独审阅后使用；本次没有执行任何业务清理。

## 8. 推荐实施顺序与验收

1. 维持免费套餐和现有所有禁止项。账户层人工核对 GitHub 额外支出预算/停止开关，检查团队是否存在独立收费集成；目前不把未核验项当成已受控。
2. 优先修复第 5 节 P1：全后台任务能力门控、三个面板的有界轮询、HTTP 总量限制、完整性不变的重复读取优化。
3. 增加 FEA 作用域的频次/容量准入，并在 UI 显示真实限制与不可用原因。金额为零不代表请求无限；超额时禁止新重操作，不能静默丢弃数据。
4. 设计云端归档/候选清理工具，先报告引用和容量，再由用户决定删除；不自动触碰现有共享业务。
5. 以上改动仅做本地单元/集成测试，本地集成库必须独立、无线上凭据。没有代码变更时不重复运行整套数值测试。
6. 用户明确要求后才手动部署，部署前检查 GitHub Actions 仍 disabled、Git 自动部署仍关闭；托管端交给用户人工检查登录、CRUD、结果读取、限额错误和停止轮询。禁止线上自动测试或为了验收创建求解任务。

本次交付为审计与配置方案，未更改业务代码、线上套餐或资源开关，未启用 Actions，未部署、未执行服务器端测试。当前硬停止政策见 [FREE-TIER-POLICY.zh-CN.md](FREE-TIER-POLICY.zh-CN.md)；本报告补充说明哪些能力原本具有免费配额，以及恢复前尚缺哪些控制。
