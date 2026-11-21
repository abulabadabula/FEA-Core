# M16：Python SDK 与前端最小集成——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M15](M15-rest-events-results.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

交付可供外部程序调用的 Python SDK，并完成当前前端保存、分析、状态与结果的最小真实集成。

## 代码归属

backend/sdk/ 或明确的独立包、backend/examples/clients/、frontend API/auth/project provider 与 fea2d/fea3d 的最小连接点、tests/contracts/。

## 接口与数据责任

SDK/save_revision/validate/create_plan/submit/wait/query_results/cancel/download；TypeScript 类型由版本化 OpenAPI/schema 生成或可重复校验，不能手写漂移。

## 实施步骤

1. 先读 frontend/AGENTS.md 与现有组件，定义最小集成边界；保留本地旧 JSON 导入、Undo/Redo 和共享布局。
2. 实现 SDK 的 timeout、退避、分页、幂等、取消与错误类型；既支持 local token 也支持 cloud bearer，不把 token 写日志。
3. 前端接入保存 revision→计划检查→提交→SSE/轮询→summary/manifest→按需结果；刷新能恢复 job。
4. 模型继续编辑时结果固定原 revision/映射并显示旧版本标识，不按当前节点顺序贴云图；变形放大只影响绘图。
5. 抽离现有 Supabase 直接依赖为可配置 auth/project/api provider，使无 Supabase 的 local profile 可以启动、读写项目和分析。
6. 提供外部 Python 小示例及相同模型 API/SDK/前端等价性检查；只在合法授权范围运行。

## 必须通过的验收

- 两个前端 FEA 工作区能完成真实 P1 悬臂/空间梁闭环，刷新/断线不丢任务。
- 无 Supabase 环境配置和外网时本地基本功能可用，云模式现有登录/项目入口不被破坏。
- 旧版本结果和编辑中新模型不会错配；SDK 重试不重复提交/计费。
- 运行仓库适用前端构建/回归与生成客户端契约检查，未执行项明确列出。

## 范围边界

不重构全 UI、不新增独立重复工具栏、不改变左右面板职责；高级云图和大型时程交给 M35。

## 交付与下一模块

SDK 包/例子、最小前端变更、local/cloud 配置、端到端演示和类型再生成命令。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

