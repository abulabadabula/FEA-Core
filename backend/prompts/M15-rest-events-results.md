# M15：REST API、SSE 与结果查询——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M06](M06-projects-model-revisions.md)、[M08](M08-solver-registry-plans.md)、[M12](M12-artifact-storage.md)、[M13](M13-durable-jobs.md)、[M14](M14-isolated-workers.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

对外提供稳定的 REST/OpenAPI、异步事件与结果查询，使前端和外部程序可完成真实闭环。

## 代码归属

api/routes/、api/schemas/、api/error_mapping/、application/result_queries/、contracts/openapi/、tests/contracts/http/。

## 接口与数据责任

/api/v1 的项目/模型/revision/validation/plan/job/cancel/events/result summary/manifest/query/artifact 路径；API 只编排应用服务，不包含第二套业务逻辑。

## 实施步骤

1. 实现 P1 必要端点与统一错误/分页/大小限制/鉴权；保存返回201/ETag，异步提交202/Location，冲突/未支持/限额使用既定状态码。
2. 创建 job 必须带 plan ID/hash 和 Idempotency-Key；服务器注入主体，不采信 body user_id/tenant_id。
3. 实现 GET job/status 与 SSE，从持久 event sequence 恢复 Last-Event-ID、心跳与过期重置；重连鉴权并设置代理缓冲要求。
4. 实现 summary/manifest 和有上限结果 query，按 result/case/entity/component/station 切片；对长查询/导出提供异步契约，不无限阻塞。
5. 提供 fetch streaming + Bearer 或同站 cookie 方案，不能把长期 JWT 放 URL；支持轮询 fallback。
6. 生成真实 OpenAPI/JSON Schema，统一请求/响应与错误实例；受控下载流或短时链接返回前检查当前权限。

## 必须通过的验收

- HTTP 层真实保存→计划→提交→状态/SSE→summary→切片→下载端到端通过，不能只 mock 服务。
- 重复 POST 只产生一个 job；ETag 冲突、超大 JSON、越权 ID、坏单位和 unsupported feature 正确响应。
- SSE 断线重连补事件且不串项目，已撤销成员不能重连/下载。
- 浏览器刷新后可列出并恢复任务；API 内存与长连接数量有限制。

## 范围边界

不开放通用 SQL/表达式查询，不一次性把全部数组序列化进 job 状态，不让 API 线程求解。

## 交付与下一模块

可用 API/OpenAPI、客户端示例、错误契约、事件/查询限制及 M16 联调说明。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

