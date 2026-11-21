# M17：本地安装、云部署与运行 CLI——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M01](M01-project-foundation.md)、[M05](M05-identity-authorization.md)、[M14](M14-isolated-workers.md)、[M15](M15-rest-events-results.md)、[M16](M16-sdk-frontend-integration.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

实现同一代码库的无 Docker 必需依赖本地运行与可部署云运行，并提供可验证的运维入口。

## 代码归属

cli.py、deploy/、.env.example、README.md、tests/integration/deployment/、基础 CI 配置。

## 接口与数据责任

local/local-team/cloud profiles；doctor/init/serve/worker/scheduler CLI；服务 readiness 与 capability 反映真实运行条件。

## 实施步骤

1. 完成 doctor 检查 Python/NumPy/SciPy/DB/schema/引擎/目录权限；错误可诊断，日志不暴露秘密。
2. 提供本地 PostgreSQL 初始化/迁移、随机本地身份与数据目录创建流程，启动 API/Worker/scheduler；真实数据路径不自动覆盖。
3. 在 Windows 原生 Python+PostgreSQL 和 Linux 测试安装/关闭/重启；依赖有可安装路径，不能仅写 Linux 命令。
4. 提供可选容器配置与云 API/Worker 分离部署模板、健康检查、TLS/反向代理/SSE 参数、资源/连接池限额。
5. 定义多 scheduler 的租约或等效互斥，部署滚动更新时已有 job 使用固定版本；旧引擎不可用按契约等待/失败。
6. 文档说明前端 Vercel 与独立后端路由，前端 VITE 只能放公开配置；提供本地数据迁移/备份入口给 M36。

## 必须通过的验收

- 干净 Windows/Linux 环境按文档可安装、初始化并跑真实 P1 fixture；离线运行无需云身份/LLM。
- 本地默认仅 loopback，暴露局域网须启用 team 身份；进程退出不留失控子进程。
- 多实例 API/Worker 与调度器重启后 job 可恢复；SSE 代理行为通过。
- 云模板可在非生产环境部署验证，未实际验证的 provider 明确标注。

## 范围边界

不自动发布生产、不把 Docker/Redis/Kubernetes 设成最小本地必需条件、不引入未计划 SQLite 后端。

## 交付与下一模块

真实安装/启动/排错手册、支持平台与依赖矩阵、非生产部署验证及备份集成接口。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

