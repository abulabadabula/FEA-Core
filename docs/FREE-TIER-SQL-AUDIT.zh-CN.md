# 免费额度 SQL 审计

2026-11-22。对象：backend/deploy/free-tier.sql；回滚：backend/deploy/free-tier-rollback.sql。应用前必须先阅读 FREE-TIER-OPERATIONS.zh-CN.md 并完成 server-config 预检。

## 范围与逐项审阅

| 语句/函数 | 作用与审计结果 |
| --- | --- |
| CREATE TABLE IF NOT EXISTS fea.free_tier_usage | 仅新增专用计数表；每类别/已注册 FEA 身份一行，窗口滚动更新，不按请求追加日志，无邮箱、令牌或秘密 |
| ENABLE/FORCE RLS 与 REVOKE | 仅作用于新表；不向浏览器、anon/authenticated 或应用角色开放表读写；不改变已有表 RLS |
| free_tier_take | 私有原子计数；参数校验，窗口变化重置；超额抛错使整个预留事务回滚；API 无直接 EXECUTE 权限，不能自行传入更高上限 |
| free_tier_api | 必须是已有 FEA principal；固定 API 分钟/日/月及身份读/写/重读取上限。统一 advisory 事务锁、固定锁序、获锁后读取时间，避免窗口边界反向重置；不接收客户端额度 |
| free_tier_storage | 只读固定 FEA 桶的聚合文件大小；更新专用预留计数，不写 storage.objects、不操作文件、不读对象内容或密钥。先预留再请求 HTTP，失败不自动返还；上传累计预留取实际桶占用与保守账本较大者 |
| free_tier_write_guard | 新增 FEA 写入容量检查；只对云 API 角色或明确开启事务内云端标志的 UoW 生效。既有本地 Windows 默认不启用。只拒绝新后台任务 INSERT，现有任务状态变更可继续；保留原授权/不可变约束 |
| 数据库容量检查 | 聚合 FEA relation 大小和整库大小，只返回稳定错误，不返回其他业务表数据；接近 FEA 150 MiB/整库 400 MiB 时拒绝新增大写入，并留估算安全余量。其他应用可独立增长，需人工监控整个项目 |
| 项目/修订限制 | 每身份最多 10 个活跃项目；源文件 ≤1 MiB；新修订按 UTC 月计数，全站 500、每身份 200；同业务事务预留，发布失败不扣减修订额度 |
| DO 中的触发器安装 | 仅固定 8 张 FEA 表上的新名称 fea_free_tier_guard_v1；DROP IF EXISTS 只移除这一名称以便重复安装，其他触发器保留；固定白名单用 format %I 引用，无客户端标识符 |
| DO 中的 ACL | 仅撤回新表/新函数可能继承的默认授权；只向 fea_core_api 授予两个固定入口，Worker/浏览器没有执行权；不扩大现有业务表权限 |
| 所有 SECURITY DEFINER | 限定 search_path=pg_catalog,fea,pg_temp，业务表和桶完全限定；固定 SQL，无用户选择的 SQL、schema、URL、角色或文件名；由既有受信任运营角色拥有，不转交 API 角色 |
| rollback | 只删除新增的唯一触发器、4 个函数和新计数表，无 CASCADE；不删除业务表、已有行或私有文件。需先关闭 FEA 写入/回退依赖此附加能力的新 API |

不创建/删除/重建任何扩展，不触碰 Cron、Vault、Auth、public schema、其他项目或原有业务行。安装只新增计数对象和未来写入的准入触发器；不会扫描/导出个人数据。不会对现有业务数据做 UPDATE/DELETE，也不会关闭不可变修订触发器。

数据库触发器属于写入行为变更：达到上限会拒绝保存/发布；软删除不等于物理清理。所有客户端必须展示稳定错误，不自动重试形成流量循环。调用计数从新适配器启用时开始，不代表平台本月已发生用量；没有平台 Usage 数据不能据此分配全部剩余额度。

## 本地验证与线上边界

测试使用 scripts/run_postgres_tests.py 自动建立全新的 loopback、fea_test_* 数据库，禁止线上 URL。覆盖重复安装、跨实例计数、并发不超额、窗口滚动、独立身份/写/重读限制、FEA 账户项目和修订限制、存储/整库容量、错误时事务回滚、RLS/ACL、本地 UoW 兼容、缺少额度存储时失败关闭。回滚由每个测试的清理步骤在临时库运行。

云端不执行测试查询、合成插入、负载或请求探针；只允许经本地通过后的迁移应用，以及读取管理面目录元数据核对所建对象/权限。前端和后端新代码要到用户明确要求的手动部署后才生效，SQL 控制不能替代尚未部署的 API 请求计数。

免费组织总文件容量、CPU、函数调用、其他项目用量、缓存/非缓存出站仍按平台 Usage 人工核对；本 SQL 只能限制 FEA 的新增行为，不能限制其他应用或保证服务一直在线。禁止超额购买和套餐升级。
