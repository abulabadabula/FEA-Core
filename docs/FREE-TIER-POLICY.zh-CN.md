# 免费套餐与本地验证政策

> 历史阶段记录。当前受限线上计算以 [受限计算发布审计](FREE-COMPUTE-RELEASE.zh-CN.md) 和 [强制操作规范](FREE-TIER-OPERATIONS.zh-CN.md) 为准；Actions、付费操作、线上自动测试仍严禁。

生效日期：2026-11-22。用户要求 GitHub、Vercel、Supabase 均免费。GitHub Actions 保持禁用；所有自动测试只在本机运行，线上人工测试由用户执行。

| 平台 | 核对结果 | 当前控制 |
| --- | --- | --- |
| GitHub | 用户说明为 Free；Actions enabled=false，无排队/运行中任务；测试产物 0，原约 60 MiB npm 缓存已清除（缓存清单 total_count=0） | 删除唯一工作流 backend.yml，禁止启用、重建、触发 Actions |
| Vercel | 团队 billing.plan=hobby，status=active | 两个项目停止 Git 自动部署；Ignored Build Step=exit 0，新 Preview 构建关闭，旧后端 Preview 受 Vercel Authentication 保护；Production 网站保留 |
| Supabase | 组织 plan=free、tier=tier_free | 只停止专用 FEA Cron，云端接收 accepting=false；保留已有 Auth、模型、结果及其他应用数据 |

额度告警不等于已产生账单。Vercel Hobby 不能购买超额用量，超限通常暂停功能；Supabase Free 不收取用量费用，超限可能受限。GitHub Actions 超额时，无有效付款方式会阻止使用；若账号有付款方式，应将 Actions 预算设为硬停止。本次没有修改账户付款方式或预算，也没有升级套餐。

来源：[GitHub Actions 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)、[Vercel Hobby](https://vercel.com/docs/plans/hobby)、[Supabase 费用控制](https://supabase.com/docs/guides/platform/cost-control)。

## 代码调整

- 删除 Actions 工作流及 storage_probe.py、sandbox_probe.py、storage-probe-requirements.txt 三个部署测试文件。保留只在本地运行的回归测试。
- 两份 vercel.json 设置 git.deploymentEnabled=false。后端不安装 cloud extra、不声明 Queues subscriber，构建上下文排除 queues/。
- Settings 拒绝云端分析开关 true 和 Vercel 非空求解器列表。Sandbox、Queues、云端 Worker、补偿和快照检查在外部调用前由代码硬锁拒绝；环境变量不能解锁。
- 保留原有生产实现供恢复审阅；Cron 安装/引导 SQL 现在直接拒绝执行，精确回滚文件保留。
- 外部 S3（包括 AWS 默认端点）被配置校验拒绝，仅允许本机 loopback S3 模拟。Supabase Free 存储保留已有结果访问。
- 主分析进度的云端 pollOnly 路径改为每 5 秒刷新、最多 2 分钟，不开启长时间 SSE；Windows 本地 SSE 保留。导出/频谱的三个独立面板仍有每秒轮询，尚需修复，不能视为已全部受限。
- 运行源代码未发现 AI 付费 API、支付服务、自动升级套餐、自动创建云主机或外部收费遥测调用；日志写入进程日志。正常网页、API、数据库、Auth 和存储访问仍消耗免费额度。

## 云资源与操作边界

Production/Preview 及验收分支的分析开关已关闭，求解器 allowlist 清空，FEA Cron 已停止。本次创建的两个 Sandbox 快照和两个命名构建环境已删除，移除约 1.91 GB 快照数据；业务结果未删除。

自动审批拒绝删除 21 个旧 Preview 部署和 8 个环境变量，理由是可能损坏回滚及恢复能力；这些保留项已受访问保护、关闭自动构建及云端接收，运行快照已删除。未暂停 Production 网站，未删除数据库或业务文件。

平台调用仅用于关闭资源和读取管理设置，不向线上应用发送健康探针、合成任务、基准或测试请求。代码会同步私有 GitHub，本次不部署。代码硬锁及轮询调整在用户明确要求的下一次手动部署后生效；平台级关闭已经生效。旧文档中的云端启用及服务器验收步骤均已作废。

本地验证记录：后端费用锁、配置、存储边界及 SDK 模拟测试 58 项通过；前端协议测试 20 项通过；前端生产构建通过；相关 10 个后端源文件类型检查通过。没有执行任何服务器端测试。

## 免费额度分类与后续差异

[完整免费部署评估与推荐配置](FREE-DEPLOYMENT-ASSESSMENT.zh-CN.md) 区分付费路径、免费但有限的服务，以及尚未实现的准入和清理。Sandbox/Queues 具有 Hobby 免费额度；当前关闭属于更保守的仓库政策，并非它们必然收费。本报告不授权恢复云计算或部署。

## 2026-11-22 评估后的限额实施

强制操作要求见 [免费运行操作规范](FREE-TIER-OPERATIONS.zh-CN.md)，所有推送、部署和服务器配置修改前必须重新审视并运行本地预检。AGENTS.md 已加入要求，本地 Git pre-push hook 运行离线预检；新克隆需按规范安装 hook。

已应用：Vercel 后端 Production/Preview 的 FEA_API_MAX_REQUESTS=8、FEA_API_MAX_STREAMS=2、FEA_API_STREAMS_PER_IDENTITY=1；不改密钥，不部署。Supabase 已应用 fea_free_tier_guards_v1，新增私有计数表、4 个函数和 8 个唯一命名的 FEA 准入触发器。未删除业务数据、未更改 Auth/Cron/扩展。SQL 及精确回滚经过独立本地 PostgreSQL 测试；[SQL 审计](FREE-TIER-SQL-AUDIT.zh-CN.md)。云端仅核对管理目录与权限，没有运行功能测试。

待明确手动部署后生效：全部三个派生任务面板的 5 秒/120 秒云轮询、后台/卸载停止；主分析总请求数和硬截止；共用后台提交拒绝；HTTP 2 MiB 总包；每实例并发 8、池 1/overflow 0、禁云 SSE；跨实例已认证请求计数与存储预留适配器；单请求内 1 MiB 私有对象复用；API 最大 30 秒、前端静态缓存和测试上传排除；FEA 云端只允许受邀账户登录，不调用共享项目的注册/邮件接口。数据库写入触发器已存在，API/存储计数需配套新代码才接通，不能声称所有限制已在旧部署生效。

固定准入：全站每分钟 120、每 UTC 日 3,000、每 UTC 月 100,000；非基础读取在日/月预算 80% 时先停；每身份每分钟读 30、写 6、重读 6。FEA 数据库 150 MiB/整库 400 MiB 边界，活跃项目每账户 10、修订每账户每 UTC 月 200/全站 500；固定桶累计保守上传预算 200 MiB、按最大读回字节预留出站 1.5 GB/月；原有单文件 1 MiB。缺少计数能力时失败关闭，不回退无界调用，也不自动购买容量。

平台组织总量、实际 CPU/内存时、CDN 和其他应用用量仍需人工查看 Usage；未自动清理业务数据或设置线上定时任务。免费预算不能代替完整账单核验。

本地验证：后端相关测试 45 项、全新 loopback PostgreSQL 集成 13 项、前端协议/轮询 20 项通过；前端生产构建通过，相关 11 个后端文件类型检查及相关源文件 Ruff 检查通过。没有服务器功能测试，没有创建新部署。
