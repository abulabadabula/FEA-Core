# 受限线上计算：审计与发布规范

2026-11-22。用户要求完善线上计算并继续免费政策。本文件补充 FREE-TIER-OPERATIONS.zh-CN.md；历史“完全关闭云计算”记录由本次明确授权的 native2d-free-v1 配置取代，其余禁令保持有效。

## 产品范围

本节记录 native2d-free-v1 历史范围：native-2d 二维线弹性静力，300 DOF、30 秒、512 MiB 子进程，输入和合计输出 1 MiB。2026-11-24 用户明确授权的三维杆梁、板壳与楼板连接扩展，按 [受限三维发布规范](FREE-STATIC-3D-RELEASE.zh-CN.md) 的 native-static-free-v2 执行。模态、时程、非线性、频谱及后台导出仍不开放。模型基础检查通过不代表稳定性已评估；计划审查和真实求解的稳定性、残差、平衡及结果校验继续执行。

账号每日 20 次，全站每日 30 次/月 80 次（UTC，同日修订；详见免费操作规范中的集中使用推导）。提交事务成功后即占额度；失败或重试不自动退还分析次数，重复同一 Idempotency-Key 不新增任务。用户先保存模型、审查新计划，再提交；不得为重试重复创建任务。

VM 仅 1 vCPU/2 GB、75 秒、非持久、无端口/凭据/出网；finally 销毁。全站单计算并发。失联分配受 180 秒隔离窗口限制；过期 lease 和 fencing 阻止旧进程发布。每 attempt 的持久预留只能使用一次，未知结果不能重新创建同一个实例。

## SQL 逐项审计

发布仅应用 backend/deploy/free-tier.sql 中已审查的兼容变化及 free-compute.sql；不执行历史 Cron 安装文件。

| SQL 范围 | 写入与权限 | 幂等、影响和验证 |
| --- | --- | --- |
| cloud_control 的 5 个 ADD COLUMN IF NOT EXISTS | 仅专用 FEA 控制表新增审批/快照元数据；不修改 accepting | 重复执行不覆盖现有批准值；不改业务模型、Auth、扩展、Cron |
| free_cloud_usage / free_cloud_allocations | 两个 FEA 计量表，主键、CHECK、attempt 唯一外键；ENABLE/FORCE RLS，撤销 PUBLIC/浏览器/API/worker 直接访问 | 重复建表保留用量；未知成功与删除均不退还已预留资源 |
| free_cloud_profile_valid | 固定 native2d-free-v1、批准快照、至多 30 天审批、快照剩余生命周期检查 | SECURITY DEFINER 固定 search_path；无运行角色直接执行权，只供受限函数内部调用 |
| free_cloud_allocate | 专用 advisory xact lock 原子更新月预算、插入唯一资源预留 | 不授予任何运行角色。每月 VM 创建 90 次（含构建）、CPU 7,200 秒、保守内存 108,000 GB-seconds、构建 2 次；失败关闭 |
| free_cloud_reserve_build | 仅操作者可调用，key 为已验证 wheel 的 SHA-256；最多 300 秒/1 vCPU/2 GB | 每次预留终身快照 1.5 GB，历史 1,905,789,386 字节计入 5 GB 自定终身预算；删除不返还。两个历史 deleted 快照大小已从管理面核对 |
| free_cloud_reserve_attempt | 仅专用 worker；核验角色成员、审批快照、接收开关、analysis 类型、活动 attempt、lease、fencing、outbox 和 VM 隔离窗口 | 当前 attempt 仅一次分配；重复/旧 token/额度耗尽在 SDK 创建前拒绝。本地并发事务已验证 |
| free_cloud_consume | 仅 worker，验证快照和当前可处理 generation；每月最多 600 次获准进入处理 | 过期/终态/重复消息不启动 VM。此数不是平台函数调用硬上限，拒绝和重复投递已有固定平台开销 |
| free_cloud_delivery | 仅 API；transaction-local tenant/project/principal 必须匹配任务提交者 | 仅既有 outbox 已准入任务，generation ≤3，每代最多 8 次、间隔 ≥60 秒，原子领取发送许可；无新任务/新提交额度 |
| free_cloud_submission_guard + fea_free_cloud_submission_v1 | 仅在 analysis_jobs 新增唯一命名、延迟到提交的约束触发器 | 必须在同一事务已有 outbox、批准和限额；仅 marker 无法绕过准入。重复安装只替换此专用触发器，不替换其他任务触发器 |
| free_cloud_status | 仅 API，返回固定限制、全站剩余量及当前作用域账户的剩余量 | 不返回快照 ID、其他账户数据、Vault/密钥；前端人工点击查询，无预算轮询 |
| free-tier.sql 的 analysis_jobs 分支 | 原“全部禁止 INSERT”改为仅固定云事务 marker 可继续 | 上述延迟触发器和 cloud_admit 同事务再次校验，不能只靠 env 或 marker 解锁；原 API、项目、修订、容量、出站预算保持 |
| ACL DO block | 撤销新对象默认 PUBLIC 以及 anon/authenticated/service_role 的执行权；仅给 API delivery/status、worker reserve_attempt/consume | 辅助函数和构建函数不给运行角色；RLS 和原身份授权保留。无前端数据库直连 |

所有 SECURITY DEFINER 函数均位于私有 fea schema，固定 pg_catalog,fea,pg_temp 搜索路径；需要跨租户计数的函数由受信任数据库所有者执行，入口限定可信服务身份及具体作用域。它们不为 API 角色增加直接表访问或 BYPASSRLS。新增预算表的旧数据不会被自动清理，以保留终身资源账。

没有 DROP/重建扩展，没有改其他 Cron、已有表/文件内容或 Auth；DDL 仅涉及上表中的 FEA 对象。云端只核对目录、权限、配置及资源元数据，不运行合成业务查询。

## 本地资格凭据与镜像

先在本机运行 deploy/build-cloud-receipt.py，运行已有独立解析算例资格验证，冻结源码、numpy/scipy/包版本及能力规则。生产注册只检查固定凭据，绝不回退为在线算例。每次后端 Python 源码修改必须在本地重新生成，预推送检查会拒绝过期凭据。

本地打包 wheel，核对 403 个源码的归一化哈希和 JSON 凭据确实进入 wheel；排除测试、凭据和本地数据库。上传镜像构建只安装锁定运行依赖和这个 wheel。镜像构建不执行 import、自检、探活、测试或用户模型；完成后取不可变快照并销毁构建环境。仅当前版本/必要上一版本可保留，不自动重建、保活、续期或升级。

快照创建默认 7 天到期，因此必须显式记录审批范围内的到期时间（本次目标 30 天）；到期或审批失效直接暂停。平台 Sandbox Hobby 快照额度是 lifetime，不能删除后假设恢复额度。来源：[Sandbox 价格与免费限制](https://vercel.com/docs/sandbox/pricing)。

## 发布顺序

1. 重新阅读免费运行规范；仅确认 GitHub Actions disabled、Vercel Hobby、Supabase Free、Git/Preview 自动部署关闭。人工检查组织共享 Usage；无法取得完整 Usage 时必须如实记录，不宣称余额保证。Observability Plus 是付费功能，不为查用量升级。
2. 通过本地测试、类型/格式检查及 SQL 审计；固定源码后生成凭据与 wheel。
3. 保持 accepting=false，安装免费 SQL 附加项；核对元数据及 ACL。
4. 操作者为本次 wheel 预留一次镜像预算，完成无测试的依赖镜像构建，记录实际 size/expiry。失败不得无界重建。
5. 仅 Production 配置计算标志、固定 profile、精确 native-2d allowlist 和批准快照。Preview 仍关闭计算。密钥不输出、不上传前端。
6. 手动 Git-source 发布后端及前端；只使用本次部署的 Ignore Build Step 覆盖，不改项目默认 exit 0，不开 Actions 或 Git 自动构建。生产私有 subscriber 使用专用 topic/group；max_concurrency=1、最多 4 次平台投递、15 分钟保留。API 最多 30 秒；私有 consumer 最多 120 秒，其内数值子进程仍 30 秒。
7. 从管理面确认部署 READY、对应 commit 和别名，确认 subscriber 配置。再按实际快照更新专用控制记录、审批有效期和 accepting。代理不调用线上 API 或提交模型。
8. 用户人工测试：保存二维小模型 → Review analysis plan → Submit reviewed plan → 查看任务和位移/反力。每 5 秒有限刷新、最多 2 分钟；超时用 Refresh task status。卡住时用 Recover this task，不新增提交。免费次数可能已被你之前当天的任务占用，不能为验收重置账。

## 回滚

先将 fea.cloud_control.accepting=false；关闭 Production FEA_CLOUD_ANALYSIS_ENABLED、清空 allowlist，恢复稳定 modeling-only 部署。按 free-compute-rollback.sql 撤销专用新触发器和运行入口授权，保留预算账与业务数据。仅停止/删除本次 FEA 构建环境；正常结果、模型、Auth 和其他应用不清理。保留当前和上一稳定部署供人工回滚。

没有执行线上测试不等于数值链路已在 Linux 生产验收；本地验证和管理面 READY 仅支持发布，实际在线求解和下载由用户人工确认。

## 本次镜像保存故障的受控补救

首次构建 wheel SHA-256 为 77b5e88f1ede1bdaf873f24dfe9d31dce05919c4a9e0cd0b2cd0e1bd928fd596。依赖安装和文件校验完成，但连接器命令等待消耗了大部分 300 秒窗口，快照请求返回 410 stopped；管理面没有新快照。实例未运行任何数值测试，原预算完整保留。

补救仍使用同一个本地验证 wheel；不改数值代码或资格凭据。预留另一笔唯一、明确标记 snapshot-recovery-1 的构建账，由原私有操作者 helper 完成，API/worker 无 helper 执行权。此账不是重试原分配，也不退款；合计两次构建均进入 CPU/内存/创建/终身快照预算。没有第三次自动构建或续期。

修正流程先完成上传，随后用本地缓存 CLI 连续等待安装完成并立即创建快照，避免分散的连接器命令审批耗尽实例窗口。单实例仍 300 秒/1 vCPU/2 GB，不延长生命周期，不运行算例。若本月两次预算已耗尽而仍失败，停止发布计算并保留建模功能，不突破预算。

## 运行状态与二维修订修复

前端必须接受后端已声明的 configured（存储、快照、队列）及 manual_recovery（调度）状态，同时继续拒绝不完整/未知状态和假就绪。修复不通过线上探针验收。

二维界面原先在 definitions 缺省时显示默认 DEAD/LIVE，但修订只序列化原始 model，漏传定义。现由统一 serializeModel2D 保存界面实际使用的定义；原几何、约束、荷载值不变，自定义定义优先，源码原样保存在草稿。不能因为缺工况自行编造工程工况：面板提供 Define a static load case，用户指定模式与系数后重新保存。用户报错分支的草稿已只读取得，在本地修订准备逻辑确认 structurally_valid=true，未改线上草稿。

cloud-burst.sql 已逐句审阅：仅三个已知名字的 FEA CHECK 约束、单例控制行和现有只读状态函数；函数仍固定搜索路径，PUBLIC 执行权撤销，API 既有 EXECUTE 保留。没有清理业务/计量表、修改 Auth/Cron/扩展或提升资源/套餐上限。完整资源预算、审批失效、RLS、attempt 防重与未知分配的隔离窗口继续有效。

本次修复本地验证：前端协议/二维保存/轮询/诊断 36 项，独立 loopback PostgreSQL 21 项，前端生产构建和相关 Ruff 通过。首次并行构建期间本地数据库有一次 2 秒语句超时，单独重跑全部 21 项通过，未扩大超时。用户草稿副本在本地显式增加 LIVE 静力工况后，Windows 隔离子进程求解退出码 0、结果质量 passed、输出 57,279 字节；没有写入线上草稿、提交线上任务或生成新快照。集中使用 SQL 已应用，已有计数保留，线上验收仍由用户执行。

## PINNED_POSTPROCESSOR_UNAVAILABLE 的打包根因

已有失败任务的后处理器冻结值为 sha256:56d20f6de59f7701046c5f36f16bc777ef81ef6aa4812765520669f34d3309c4（Git/Linux LF）。原计算镜像安装的同版 wheel 对应 sha256:8459044421153456d5a8aba7b5ad319e5d300ed6929f7cff1fdb01f80e411189（本地构建原始混合 CRLF/LF）。本地归一化与 ZIP 字节比对已复现两者差异，没有运行新线上任务。

当前修复只更新构建方式：提交既有已批准 wheel，安装前校验其 SHA-256、403 个 Python 文件的归一化源码哈希、完整文件覆盖和固定本地资格凭据，绑定原快照 ID；所有检查通过后才把 API 构建源码恢复为该 wheel 的原始字节。构建最终显式无依赖安装同一个批准 wheel，源码目录和安装包由此一致，保留原后处理器原始字节校验及所有数值检查，不修改源码算法，不新建镜像，不改业务数据或失败记录。界面同时修正了 Â· 乱码；旧失败计划须重新审查，不能冒充成功或继续重投旧任务。

本次本地验证：7 项产物一致性/失败关闭回归、13 项相关资格凭据与成本保护回归、23 项前端协议与诊断回归通过，前端生产构建及相关 Ruff 通过。另在本地模拟 Git LF 检出、产物对齐、真实 wheel 构建，确认生成包的 403 个 Python 源文件与现有批准 wheel 逐字节相同；构建还会核对最终安装包字节。未运行线上算例、探活、下载验收或新建 Sandbox。
