# M16 接入清单：基于现有前端的实际边界

这是 M15 的联调说明，不是 M16 实现或前端验收。前端本阶段未修改、未重新构建。
已读取 [frontend/AGENTS.md](../../frontend/AGENTS.md) 及下列入口；实现时应重新核对用户后续修改。
M15 的 [真实 HTTP 协议](api.md)、[OpenAPI](../contracts/openapi.json) 与
[fetch 示例](../examples/api/fetch_events.mjs) 是接线依据。

## 已核对的入口

| 当前文件 | 当前行为 | M16 接入责任 |
|---|---|---|
| [lib/supabase.ts](../../frontend/src/lib/supabase.ts) | import 时要求两个 Supabase 环境变量，否则抛错 | 将 Supabase 创建留在 cloud provider 内；local 启动不应 import 后立即抛错 |
| [AuthContext.tsx](../../frontend/src/contexts/AuthContext.tsx)、[App.tsx](../../frontend/src/App.tsx) | AuthProvider、ProtectedRoute 依赖 Supabase User/Session | 通过可配置身份 provider 适配 local/cloud；保留现有云登录、退出和 session 刷新 |
| [Projects.tsx](../../frontend/src/pages/Projects.tsx) | 直接 CRUD Supabase projects，按 user_id 过滤 | project provider 对接实际后端 DTO；不能把 body.user_id 当作后端授权 |
| [TwoWorkspace.tsx](../../frontend/src/features/fea2d/TwoWorkspace.tsx) | localStorage、parseModel2D、JSON 导出、历史栈、FEACommands | 保留本地项目/Undo/Redo；在现有命令/左工作流增加版本保存、计划审阅和分析状态 |
| [ThreeWorkspace.tsx](../../frontend/src/features/fea3d/ThreeWorkspace.tsx)、[projectStorage.ts](../../frontend/src/features/fea3d/projectStorage.ts) | localStorage 保存 model/library，导出含 format/units 的包 | 保留原包与 library snapshot，使用 M03 已声明的导入 profile；不在浏览器重写求解映射 |
| [menuConfig.ts](../../frontend/src/features/fea/shared/menuConfig.ts)、[FEAChrome.tsx](../../frontend/src/features/fea/shared/FEAChrome.tsx) | 共用菜单与八操作工具栏，按命令 adapter 过滤入口 | 扩展共享配置与命令 adapter；不新增重复工具栏；选中属性仍在左，右 Properties 仅 library |
| [vite.config.ts](../../frontend/vite.config.ts) | `/api` 代理到 localhost:8000 | 本地可用同源 `/api/v1`；生产 API origin/路由与凭据部署由 M17 显式配置 |

当前 `tools.check` 是本地模型检查入口，不应被悄悄改成提交计算。后端检查、计划与执行是分开的步骤。
Supabase project.id 与后端 Project.project_id 的兼容迁移需显式处理，不能假定已有行属于新后端租户；
既有迁移边界见 [supabase-backfill-plan.md](schema/supabase-backfill-plan.md)。

## 一次实际分析的数据链

1. 保留原导出源码与 property library，选用已支持的 `frontend-fea2d-v1` / `frontend-fea3d-v2`
   source profile，提交 draft 并按当前 branch/draft 双 ETag 发布 revision。
   旧 geometry-only 输入仍可保存草稿；缺材料/J/荷载等不能伪造为完整可分析模型。
   3D 导出声明 force=kN、length=m，后端 profile 负责显式 SI 转换；不要标成 canonical SI 后直接上传。
2. 读取 capabilities，调用 revision validation/plan。只显示真实可用的整模型组合能力；
   plane/shell/动力等模型可编辑或存储不等于当前可求解，不能只凭“2D/3D”启用 Run。
3. POST analysis-plans 并展示被冻结的引擎/版本/设置/输出/限额、plan hash 与 expires_at。
   提交需 plan_id/expected_plan_hash/固定 Idempotency-Key。15分钟过期后新提交须重新审阅计划；
   未知是否提交成功时仍先按原键/原body重试，不能改body同时复用旧键。
4. 记录 project/model/branch/revision/plan/job ID、请求键与最后事件 sequence。
   刷新后 GET job list，再 GET 选中 job 获得 JobResponse.links；列表 items 自身是 AnalysisJob，
   不包含 links。凭据由身份 provider 当前获取，不放 URL、任务记录或日志。
5. SSE 断线按 Last-Event-ID 恢复；reset 后重读状态；网络/代理不能流式传输时用 event-history 分页。
   401/403/404 停止并更新授权状态。取消后等持久终态，完成可能在取消竞争中获胜。
   无有效 percent 时显示阶段，不能伪造进度。
6. succeeded 后取 summary/manifest，按需分页 query。空 rows + 非空 next_cursor 仍要继续；
   mask=false/null 不可显示零。结果始终绑定返回的 revision_id/plan hash/来源映射，
   编辑中模型不得按当前数组顺序接旧结果。显示旧版本标识，绘图放大不改变真实位移。
7. 下载保持当前授权，验证长度/checksum 后才接受完整文件；断流不能保存为成功结果。
   大型异步查询/导出当前明确不可用，界面应禁用或清楚处理501，不展示虚假后台任务。

## SDK 与契约检查

Python SDK 需封装保存/校验/计划/提交/等待/取消/结果分页/下载，具备有限 timeout、退避与可取消等待。
重试提交保留同一请求键；预算/认证/不可恢复错误应按 code 区分，并保留 trace_id 供诊断，勿记录 token。
SDK 不应重新实现 compiler、solver、postprocessor 或项目授权规则。
当前 httpx 是 backend dev 依赖；若 SDK 使用它，必须声明独立运行时依赖/extra，
不能只因开发虚拟环境恰好安装就声称 SDK 可用。

TypeScript 请求/响应类型必须由实际 OpenAPI/schema 生成或可重复校验；当前没有 M16 生成客户端。
对 UUID、nullable mask、事件 sequence 的 JS 安全整数边界、错误和二进制流分别处理，
不要把 JSON DTO 类型误用于 SSE/下载。
M16 应重新运行适用前端构建/现有回归、无 Supabase 本地启动及两个工作区的真实悬臂闭环；
M15 的5项客户端示例协议测试不能替代这些验收。

Linux worker、真实 S3、OIDC 目标环境、代理/压力测试与 M17 初始化/readiness 仍未验收。
3D 暂用 Pynite，用户自有计算程序的接口调整继续留待单独对话。
