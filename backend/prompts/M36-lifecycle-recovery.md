# M36：数据生命周期、备份与恢复——代码生成提示词

阶段：P1及持续；相对工作量：L（不是工期承诺）。

前置模块：[M06](M06-projects-model-revisions.md)、[M12](M12-artifact-storage.md)、[M13](M13-durable-jobs.md)、[M17](M17-local-cloud-deployment.md)、[M18](M18-observability-release-tests.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

完成模型/结果生命周期、备份恢复和真实数据迁移的可靠操作路径，作为 P1 发布门槛的一部分。

## 代码归属

application/lifecycle/、infrastructure/backup/、workers/maintenance/、cli.py、deploy/runbooks/、tests/reliability/recovery/。

## 接口与数据责任

逻辑删除/tombstone、引用/保留策略、备份 manifest(DB+artifacts+schema/config元数据)、恢复校验与 maintenance lock；秘密独立保护。

## 实施步骤

1. 实现项目/模型/result 的逻辑删除和当前权限禁止，运行任务按策略取消/完成；禁止物理删除仍被 active job/版本/study 引用的数据。
2. 为原模型、原始结果、可再生显示缓存、日志、候选设计不同保留策略；GC 有 dry-run、引用检查、fencing/lease 和审计。
3. 清理未发布 attempt 孤儿文件时检查时间窗口/活动 lease，防止清理正在上传文件；本地路径解析严格限制 DATA_DIR。
4. 实现协调数据库与对象存储的备份清单、保留和 checksum；明确一致性点、RPO/RTO 目标及实际恢复时间，不只调用一次 pg_dump 就宣称完备。
5. 提供恢复到隔离目标环境的命令/文档，校验 revision/hash、plan/job/result/artifact 引用；恢复后旧租约失效并防重复副作用。
6. 制定现有 Supabase project/本地 JSON 导入、schema 升级与 forward repair 策略；真实用户数据迁移先有可审阅预演与备份，不擅自执行破坏性切换。

## 必须通过的验收

- 真实 disposable DB+artifact 恢复后 P1 模型/结果可查询并重新分析，hash/引用一致。
- 删除/GC 与上传/发布/恢复并发不会删除仍引用文件，跨租户/根目录外删除被拒绝。
- 项目删除后新任务和下载被拒绝，旧 Worker 不能重新暴露结果。
- 恢复时租约/幂等/已发布 result 的状态明确，历史结果不因恢复产生重复收费。

## 范围边界

不对未核实路径递归删除，不只备份数据库而遗漏数值文件，不把未经演练的恢复文档标为发布验收通过。

## 交付与下一模块

可执行备份/恢复/GC CLI、操作手册、实际演练结果及数据迁移风险清单。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

