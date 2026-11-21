# M18：可观测性、安全及发布验证——代码生成提示词

阶段：P1及持续；相对工作量：L（不是工期承诺）。

前置模块：[M15](M15-rest-events-results.md)、[M17](M17-local-cloud-deployment.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

建立贯穿各模块的可观测性与发布验收，不把安全、可靠性和数值验证留成口头说明。

## 代码归属

infrastructure/telemetry/、tests/security/、tests/reliability/、tests/benchmarks/、CI、docs/release/；从 M01 起分步落地，P1 闭环时集中验收。

## 接口与数据责任

trace/request/job/attempt/result/agent/study 关联；稳定结构日志、错误指标、资源/排队度量及 release capability evidence。

## 实施步骤

1. 实现受控结构日志、trace 传播、耗时/失败/资源指标与租户信息最小化；不使用无限高基数 model/entity ID 作为 metrics label。
2. 统一数值基准目录和独立 expected 来源，区分解析误差、离散误差、平台浮点差异与容差依据；不与被测 solver 共享生成答案的代码。
3. 建立真实 PostgreSQL/文件/云 adapter 可选测试环境及 Windows/Linux 矩阵；每模块测试证据进入状态表，缺环境的 skip 不计通过。
4. 对两租户多项目执行 API/RLS/event/artifact/cache/Agent scope 越权测试；只测试已实现入口，后续新增入口扩展矩阵。
5. 执行重复提交、lease/crash、取消竞争、OOM/超时、存储/DB 部分失败等发布门槛；M36 完成后补恢复演练。
6. 构建固定模型与并发负载基准，报告 DOF/nnz/工况/输出、CPU/BLAS、峰值内存及 p95；不把未测指标写成 SLA。

## 必须通过的验收

- 错误可由 trace 定位到阶段/attempt/引擎，日志无密码/JWT/签名 URL/完整客户模型。
- CI 的数值与安全失败会阻止对应 capability/release，不被允许失败或全量 skip 隐藏。
- P1 gate 的每项有命令/输入/结果和未验证列表；所有 future capability 保持关闭。
- 集成/回归与已实现模块范围一致，发布前能复现基准结果。

## 范围边界

不以覆盖率百分比替代正确性，不重复跑无关的大测试消耗资源，不给未测云环境背书。

## 交付与下一模块

发布验收报告、可观测性配置、可靠性/权限矩阵与可重复基准命令。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

