# M15 HTTP、事件与结果接口

实现基于现有 FastAPI → 应用服务 → 授权/UoW → PostgreSQL；API 不运行求解器。
3D 继续使用 Pynite。完整可执行契约为 [OpenAPI](../contracts/openapi.json)，
类型由实际模型生成，不能用设计文档中的未来接口替代。

## 启动与前置条件

完成显式数据库迁移（当前 head `0008_query_indexes`）、受限 API/worker 角色授权、
项目成员与身份凭据配置。参见 [身份](security.md)、[队列](jobs.md)、[worker](workers.md)。
现有部署需给予 API 角色 `analysis_plans` 的 INSERT/SELECT 权限；M08 起已使用该表，
M15 新迁移仅增加任务历史索引，不新增表、不重写历史计划。

从 backend 的已同步环境显式运行应用工厂：

```powershell
.venv/Scripts/python.exe -m uvicorn fea_backend.api.app:create_app --factory --env-file .env --host 127.0.0.1 --port 8000
.venv/Scripts/python.exe -m fea_backend.workers --env-file .env
```

API 读取环境变量（上述 uvicorn 参数显式加载 `.env`），worker 为独立进程，二者共享配置的私有 artifact 存储。
选择已安装的引擎，例如 `FEA_SOLVER_ALLOWLIST=["native-2d","pynite-3d"]`。
`fea serve/init/worker` 的统一产品命令仍待 M17；readiness 仍明确 503，不能据此宣称部署验收。
Windows 计算已经实测；Linux worker 隔离仍未实施。

## 鉴权与公共行为

使用 `Authorization: Bearer …`，主体/租户来自认证上下文，不接受 body 身份。
可选同站 cookie 需服务器显式启用；有 Origin 的写请求还需当前 `X-CSRF-Token`。
不把 token 放 query string、日志或本例源码。URL 中 token/access_token/api_key（包括编码名称）被拒绝。
跨项目/租户或已隐藏资源为 404；每次读取复核当前凭据、有效期、成员关系与父级可见性。

响应含服务器生成的 `X-Request-ID`，私有数据默认 `Cache-Control: private, no-store`。
统一错误保留 `code/message`，增加 `trace_id/retryable/issues`；issues 只给 pointer/code，不回显输入。
例：`{"code":"REQUEST_SCHEMA_INVALID","message":"Request does not match schema","trace_id":"…","retryable":false,"issues":[{"pointer":"/body/revision_id","code":"uuid_parsing"}]}`。
以实际响应 message 为准，客户端按稳定 code 判断。

| 状态 | 含义 |
|---|---|
| 400 / 422 | 坏 JSON、重复键/非有限数，或 schema/不支持的分析/查询 |
| 401 / 403 / 404 | 认证、权限或不可见资源 |
| 409 | 计划过期/hash 不符、幂等键对应不同请求 |
| 412 / 428 | 保存/发布 ETag 冲突或缺少前提条件 |
| 413 / 416 | 有界输入/查询超限，或不支持/不可满足的 Range |
| 429 | 请求、流连接、预算或并发限额；带 Retry-After |
| 501 / 503 | Unsupported capability, or unavailable storage/database |

## 冻结计划与任务

以下路径均以 `/api/v1/projects/{project_id}` 开头，所有 ID 使用真实响应值。
已有模型/版本保存及 ETag 协议见 [revision-publication.md](revision-publication.md)。

| 操作 | 路径 | 结果 |
|---|---|---|
| POST | `/analysis-plans` | `{revision_id,request:PlanInput}` → 201 FrozenPlan、Location/ETag |
| GET | `/analysis-plans/{plan_id}` | 原冻结计划及 created_at/expires_at |
| POST | `/analysis-jobs` | `{plan_id,expected_plan_hash,options?}` + Idempotency-Key → 202、Location、JobResponse |
| GET | `/analysis-jobs` | limit 1–100、可选 state/cursor；JobPage.items/next_cursor |
| GET | `/analysis-jobs/{job_id}` | 状态、阶段、有限计量与 links，无数值数组 |
| POST | `/analysis-jobs/{job_id}/cancel` | 幂等取消请求；最终状态由持久队列决定 |

request 可由 [static-normalized-request.json](../examples/plans/static-normalized-request.json) 开始，
需要与所选模型/案例/引擎实际匹配。创建计划仍不求解。服务器默认补齐共享后处理策略。
有效期为 DB 创建时间起 900 秒；提交事务内再次以数据库时钟检查。
Idempotency-Key 为 8–128 字符；网络重试必须复用同一个键和请求 body。
已提交请求在计划过期后仍可按相同键重取原 job，且须通过当前授权；新键则拒绝过期计划。
冻结引擎版本或当前部署限额不再满足时明确失败，不重新规划或偷偷换引擎。
列表采用 created_at/id 降序 keyset；cursor 绑定 scope/state，刷新后可重新列出任务。

## SSE 与轮询

`GET /analysis-jobs/{job_id}/events` 使用 fetch streaming，发送 Bearer header 或同站 cookie。
断线重连发送 `Last-Event-ID`（十进制持久 sequence）；首次可用 `after=0`，两者冲突为 400。
`follow=false` 只回放当前事件并关闭。每个 job 事件为 `id: n`、`event: job`、data=JobEvent。
不要将未知百分比显示成 0/100；实际 phase/percent 以事件/状态为准。

| 帧 | 客户端处理 |
|---|---|
| job | 应用持久事件，保存最后 sequence；幂等处理重复 sequence |
| reset | 过期/未来 cursor 被重置，采用 data.after 并重新读取状态 |
| complete | 已追上终态，读状态并在 succeeded 时取 result |
| reconnect | 已到流时限，按 data.retry_ms 重连并发送保存的 ID |
| error | 权限/凭据等失效，停止流，按 code 处理；不自动无限重试认证失败 |
| `: heartbeat` | 保活注释，不改变任务进度 |

每次 poll 重验权限，用短事务读最多 100 条事件，连接不持有数据库事务。
响应 `X-Accel-Buffering: no`；反向代理还需关闭 SSE 缓冲并配置合适的读超时。
默认 poll 1 秒、heartbeat 10 秒、连接最长 30 秒，客户端必须支持正常重连。
断开、发送异常、到时或撤权均释放流名额。代理不支持 SSE 时轮询
`GET /analysis-jobs/{job_id}/event-history?after=n&limit=100`，使用 items/next_after/has_more，
并读取 GET job。不得每次从零重复下载历史。

浏览器示例：[fetch_events.mjs](../examples/api/fetch_events.mjs)。生产 SDK/ViewModel、
渲染和持久 UI 状态属 M16；本阶段未修改前端。

## 结果与受控下载

| 操作 | 路径 | 响应 |
|---|---|---|
| GET | `/analysis-jobs/{job_id}/result` | 已原子发布的 ResultOverview，含 summary/quality/provenance |
| GET | `/results/{result_id}/summary` | 同一有界概览，无全部数组 |
| GET | `/results/{result_id}/manifest` | 版本、字段与 artifact 引用、ETag |
| POST | `/results/{result_id}/queries` | ResultQuery → ResultSlice |
| GET | `/artifacts/{artifact_id}` | 无内部存储 key 的描述 |
| GET / HEAD | `/artifacts/{artifact_id}/download` | 已发布私有文件；单段 Range/ETag/条件请求 |
| POST | `/results/{result_id}/exports` | ExportRequest + Idempotency-Key; 202 durable CSV/JSON task |
| GET | `/export-jobs/{job_id}` | Frozen source, durable export status and final artifact reference |

切片示例：

```json
{"field":"nodal_translation","case_ids":["LC1"],"entity_ids":["node:2"],"components":["UY"],"limit":200}
```

字段、case/entity ID 应从本次模型/manifest 取值，不假定示例 ID 总存在。
member 字段允许 station_min/station_max（米，含端点），只筛选已存站位，不插值。
下一页沿用原筛选条件和返回 next_cursor；limit 可变。cursor 绑定 result/不可变 checksum/scope/筛选，
不是授权 token。rows 为空且 next_cursor 非空表示扫描预算用完，仍需继续。
缺失 DOF 保持 null/availability=false，不能显示为零。原始符号、单位和质量结论沿用 M11。

查询上限：每页 1,000 行/512 KiB；每次扫描 5,000 行/2 MiB/约 2 秒，单行最多 64 KiB，
可同步查询 fields 文件最多 64 MiB。扫描计时不含存储打开/完整 checksum 验证；这些仍产生 I/O，
不是总请求延迟保证。同步接口以有界分页停止；超大文件明确 413。
Static asynchronous CSV/JSON exports now run on the shared durable queue. Large selections
use bounded query pages and produce an authenticated artifact; see [limits and formats](static-exports.md).
The dated M15 record remains historical and does not imply dynamic-report support.

下载支持 `Range: bytes=start-end`、`start-`、`-suffix`；不支持 multi-range，416 带 Content-Range。
强 ETag 为加引号的 `sha256:…`，If-Range 不匹配退回全文件；If-None-Match 命中也先复核授权与完整性。
GET 在响应头前验证 metadata/实际 checksum，并在每个块前复核权限，最长 300 秒。
流中撤权会终止连接；客户端必须检查 Content-Length/完整 checksum 后才提交下载文件。
HEAD/304 不能绕过授权，staged/failed 文件不可下载。没有公开文件 URL 或长期云签名链接。

## 配置、验收与交接

默认全局 64 个活动请求；SSE/下载合计最多 16 个流、同一 principal 最多 4 个流，超额 429。
入口 JSON 总量最多 12,582,912 bytes（内部模型/源码还有各自限制）。配置示例见 `.env.example`。
这些是每个 API 进程的准入上限，横向多实例的全局协调/性能承诺仍未验收。

M16 应复用真实生成契约，保存 revision/plan/hash/Idempotency-Key/job ID，刷新后列举任务；
SSE 恢复 sequence，失败时轮询，任务取消等待持久终态；按 result/筛选分页并保留单位与 availability。
Do not use SSE/status as the entire result. Current export contracts and limits are in
[static exports](static-exports.md); the original M15 acceptance below is historical.
具体前端入口、auth/project provider 边界与不变项见 [M16接入清单](m16-handoff.md)。
本地验收与已知缺口见 [M15 note](../implementation-notes/M15.md) 和
[实际验收回执](../examples/api/acceptance.json)。

## Source connection report

`POST /api/v1/projects/{project_id}/revisions/{revision_id}/connection-check` accepts `ConnectionCheckSettings`, requires model-read permission and returns a source-bound report with authorization revalidation, ETag and private/no-store caching. It creates no analysis records. See [connection contract](connections.md).
