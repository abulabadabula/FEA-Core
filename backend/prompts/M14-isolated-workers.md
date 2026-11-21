# M14：计算 Worker、隔离与原子发布——代码生成提示词

阶段：P1；相对工作量：XL（不是工期承诺）。

前置模块：[M11](M11-postprocessing-quality.md)、[M12](M12-artifact-storage.md)、[M13](M13-durable-jobs.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

把持久任务运行在可取消、有资源上限的独立计算子进程中，并一次可见地发布结果。

## 代码归属

workers/runner/、workers/monitor/、workers/publication/、infrastructure/processes/、tests/reliability/workers/。

## 接口与数据责任

SolveContext、ProgressEvent、CancelToken、AttemptOwnership；Worker 读取冻结 revision/plan、核对 hash，计算子进程只得到纯数据和受控工作目录。

## 实施步骤

1. 启动前复核权限/预算/引擎版本，从数据库读取指定 revision；将数据库凭据保留在监护进程，不传给求解器。
2. 分离监护与数值进程，监护维护 heartbeat/取消/资源计量；数值任务无进度时 phase+null percent，不编造百分比。
3. 控制 worker 并发、BLAS/OpenMP 线程、墙钟/CPU/内存/输出限制；Windows spawn/进程树和 Linux 进程组使用实际可行机制。
4. 实现协作取消、grace deadline 与强制终止整个进程树，捕获 crash/OOM/timeout，写清错误类型与有限诊断。
5. 流水线调用 compile→adapter→postprocess→artifact 写入校验，最后在 DB 事务检查 active attempt/fencing/state 后创建唯一 result_set 和终态事件。
6. 处理文件成功 DB 失败、取消与完成竞争、老进程迟到、日志超量；孤儿数据交给 M36，不暴露未发布 manifest。

## 必须通过的验收

- 真实 2D/3D 分析从数据库快照执行并发布可查询结果；中途修改 branch head 不影响输入。
- kill 子进程/监护进程、lease 过期、上传中断和事务失败均不产生半个成功结果。
- 取消可终止进程树，数值求解卡住不使 heartbeat/取消接口失效；Windows/Linux 均验证。
- 旧 attempt 迟到无法覆盖新结果；budget/内存超限明确失败，不能自动扩大限额。

## 范围边界

不让 solver 直接写 job state，不从 Python 线程强杀替代进程隔离，不在此处静默换引擎。

## 交付与下一模块

可运行 Worker、故障矩阵证据、正式结果发布事务和本地启动命令。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

