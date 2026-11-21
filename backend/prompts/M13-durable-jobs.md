# M13：持久任务、租约与预算调度——代码生成提示词

阶段：P1；相对工作量：XL（不是工期承诺）。

前置模块：[M04](M04-database-repositories.md)、[M05](M05-identity-authorization.md)、[M06](M06-projects-model-revisions.md)、[M08](M08-solver-registry-plans.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

实现以 PostgreSQL 为真相来源的可靠任务与资源预算调度。

## 代码归属

application/jobs/、workers/scheduler/、infrastructure/db/jobs/、migrations/、tests/reliability/queue/。

## 接口与数据责任

analysis_jobs/job_attempts/job_events、幂等请求记录、lease/fencing、budget ledger；queued/running/retry_wait/cancel_requested/终态遵守 Architecture。

## 实施步骤

1. 在事务中校验计划/版本/主体/预算并创建 job+初始 event，幂等 key 绑定主体/操作/请求 hash；相同 key 不重复扣预算。
2. 用短事务 FOR UPDATE SKIP LOCKED/CAS 认领，创建递增 attempt/fencing token 和服务器时钟 lease，退出事务才计算。
3. 实现 heartbeat、过期 lease 回收、有限退避与错误分类；模型/奇异/不收敛不做基础设施盲重试。
4. 实现 queued/retry_wait 取消和 running 取消请求、终态互斥与事件 sequence；M14 负责实际停止计算及发布 CAS。
5. 按 tenant/project 预留并发/预计预算，计量实际消耗并对重试/失败结算；给小交互任务和批量 study 公平调度，防止队列饥饿。
6. 暴露 scheduler/worker 的受控 repository 用例，执行前重查项目/授权；broker 暂不引入，未来 outbox 扩展留清晰边界。

## 必须通过的验收

- 真实 PostgreSQL 多 Worker 同时认领不出现有效双 owner；重复提交返回同一 job，不重复收费。
- Worker lease 过期后旧 token 无法写状态/发布结果；心跳与取消竞争终态一致。
- 网络故障有限重试，模型错误不重试；重试次数/累计预算严格限制。
- 并发候选不能超出租户预算，单租户大任务不饿死其他租户的小任务。

## 范围边界

不使用内存队列或 FastAPI BackgroundTasks 代替持久队列；不承诺只执行一次，不执行 solver 数值循环。

## 交付与下一模块

状态迁移表、CAS/租约 API、故障注入测试、预算账本与 M14 所需 ownership 协议。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

