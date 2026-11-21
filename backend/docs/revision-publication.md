# M06：模型保存与不可变发布协议

M07 进度补记：HTTP 工厂已接入真实 ModelValidator，新发布可冻结深层诊断；另有针对明确 revision 的 [验证/编译接口](validation-compilation.md)。以下未配置 port 的语义仍适用于显式构造且不注入验证器的内部调用和旧历史；analysis_ready 仍为 false，M08/求解器尚未实施。

应用入口：`application/projects/service.py`、`application/models/service.py`。HTTP adapter 是 `api/models.py`；API、SDK 和未来 Agent 应调用同一应用服务，不直接写正式版本。所有用例使用 M05 身份/动作授权及 M04 的短事务 UoW/Repository。

## 实际接口

下列路径均以 `/api/v1` 开头，除 health 外需要身份。项目 ID 只是资源地址，tenant_id 只是在建立/列出项目时选择空间，不是身份凭据。

| 方法/路径 | 行为与动作 |
| --- | --- |
| POST /projects | 在 active tenant owner/admin 空间新建项目，支持明确的既有 project UUID；冲突不覆盖 |
| GET /projects?tenant_id=… | 仅列出当前成员可读的活跃项目，limit/offset 分页 |
| GET/PATCH/DELETE /projects/{project_id} | 读取 / 重命名 / 逻辑删除；变更要求 project:manage |
| POST/GET /projects/{project_id}/models | 新建带 main 分支的模型 / 分页列模型 |
| GET/PATCH/DELETE /projects/{project_id}/models/{model_id} | 读取 / 重命名 / 逻辑删除模型 |
| GET/POST /projects/{project_id}/models/{model_id}/branches | 列分支 / 从同模型的明确 revision 创建候选分支 |
| PUT /projects/{project_id}/branches/{branch_id}/head | 强 ETag + base CAS，显式移动 head，不自动合并 |
| POST /projects/{project_id}/branches/{branch_id}/drafts | 建立该分支草稿；每分支一个，重复建立返回 409 |
| GET /projects/{project_id}/drafts/{draft_id} | 取回草稿、源字节文本、ETag 与输入诊断 |
| PUT /projects/{project_id}/branches/{branch_id}/drafts/{draft_id} | 以草稿强 ETag 替换完整编辑内容 |
| POST /projects/{project_id}/branches/{branch_id}/revisions | 以分支/草稿双 ETag、base 和完整源文发布 |
| GET /projects/{project_id}/revisions/{revision_id} | 校验 hash 后读取指定版本的源文、SI 模型与库快照 |
| GET /projects/{project_id}/models/{model_id}/revisions | limit/before 分页版本历史，包含该模型各分支已发布版本 |
| GET /projects/{project_id}/revision-comparison?left=…&right=… | 同项目/同模型两个可见版本的 hash、base、作者等比较元数据 |

读取要求 model:read，模型/草稿/版本/分支变更要求 model:write。viewer/analyst 不能编辑；editor 可编辑但不能建立 tenant 项目或管理项目。服务账号还受实际 credential scope 限制。任一子 ID 不属于当前项目时返回统一 404；可见资源缺动作返回 403。API 不接收 user_id/principal/scope 对象。

分页 limit 为 1–100。项目/模型列表按 offset；版本历史按 `(created_at,id)` 降序，用本页 next_cursor 作为下页 before，游标也必须属于当前可见模型。比较只返回元数据和 same_content/same_source，不生成工程等价性或自动合并结论。

## 源文与草稿

输入采用 `source_document` 字符串保存完整原始 JSON 文本，同时明确 source_profile 与 base_revision_id（首次为 null）。支持 `canonical-si/1` 和 M03 的三个 frontend profile；不猜测版本/单位。UTF-8、JSON object、重复键、NaN/Infinity 和大小边界由共同解析路径检查。源字节上限 10 MiB；整个 HTTP JSON 请求上限 12 MiB，包含字符串转义后的 envelope，chunked 请求同样受限。

草稿允许 schema 不完整或缺 J，保存原文、JSONB、profile、base 和版本；诊断不会替用户补材料、扭转刚度、支座或荷载。正式发布必须得到完整 M02 结构契约与合法引用；输入不完整返回 REVISION_INPUT_INVALID/422，原草稿保留。GET 草稿可恢复确切源字节文本；兼容 M04/受控直写草稿没有 bytes/profile 时，发布仍从请求提供的明确 profile 重新规范化，要求 JSON 内容匹配当前草稿。

草稿 ETag 为 `"draft:<UUID>:<version>"`，分支为 `"branch:<UUID>:<version>"`。必须原样使用强 ETag，不接收 weak tag、wildcard 或多值；缺少返回 428，旧值/错误资源/不符 payload/base 返回 412。HTTP 同时返回 ETag header，并通过 CORS expose_headers 允许 UI 读取。

## 发布事务与冲突恢复

1. 验证身份/项目动作，解析完整源文，用 M02/M03 规范化及诊断。M07 深层 validator 是明确 port；未配置会记录 DEEP_VALIDATION_NOT_AVAILABLE，不伪造通过。
2. 同一 UoW 锁定目标草稿，检查草稿和分支关系、两个 ETag、保存的源文/profile/base 与请求完全一致、base 等于当前 head，以及维度匹配。没有原始字节的旧草稿按 JSON 内容匹配。
3. 插入完整 revision：原始 bytes/JSONB、规范 bytes/JSONB、source/content hashes、材料/截面库快照、mapping、作者/base、导入与发布版本 provenance，以及绑定 content_hash/时间的验证摘要。
4. CAS 更新 branch head/version 并显式 commit。任一异常、CAS 失败或提交失败，revision/head 共同回滚；不会留下已插入但未正式发布的孤儿。

成功返回 201、revision metadata 与新分支 ETag。发布不清空或偷偷改写草稿；412 后可 GET 草稿恢复编辑内容、读取最新分支/历史/比较，再由用户显式保存新的 base/内容和重试。不会 last-write-wins 或自动合并。每次鼠标编辑只更新草稿，不自动生成正式版本。

材料/截面选择仍来源于调用者现有属性库；提交必须携带完整 library。正式版本保存当时精确库对象和规范模型中的 SI 属性；后来修改原库不影响旧 revision。M06 没有新增服务器全局属性库 CRUD，也不在 Worker 读取时查询可变库。

## 验证摘要与后续分析

M06 的 ReadinessReport 固定 analysis_ready=false，包含输入是否结构完整、深层检查是否安装、validator_version、content_hash、checked_at、issues。几何/物理问题可通过真实 M07 port 记录并随版本冻结；没有 M07 时明确未检查。发布不生成 plan、job 或数值结果，也不能因为有效 fixture 保存成功就运行。

M07/M08 将在指定 revision/hash 上提供深层检查和能力/计划。后续更完整的验证应存为新的有版本报告，不能更新不可变的 publication_metadata。0004 前已有 revision 的 publication metadata 为 `{}`，读取 validation=null，表示没有这份证据，绝不表示 ready。Worker 所需 RevisionRepository 已能按明确 scope/revision UUID 读回完整且可复核的 bytes。

## 逻辑删除与数据库边界

0004 追加 deleted_at（项目/模型）、可恢复草稿字段与冻结 publication_metadata，不改写旧迁移或重算旧 hash。API 与 discovery/repository 过滤已删除资源；RLS 对所有子资源增加活跃项目/模型约束，捕获的旧 scope 也不能继续读取已删除模型的 revision。保留原始行和历史，物理清理由 M36 实施。

PostgreSQL 更新新行也可能要求满足 SELECT policy；实现允许有当前管理/写动作的服务器角色看见对应删除标记，以完成逻辑删除。API 的活跃过滤仍是必要边界；只读成员看不到已删除行，子资源的 SQL 策略始终要求父资源 deleted_at IS NULL。没有给普通运行账号 owner/BYPASSRLS，也没有用 SECURITY DEFINER 绕过业务 RLS。四张可变表移除物理 DELETE policy；误调用 DELETE 不删除行。参考 [PostgreSQL 17 CREATE POLICY](https://www.postgresql.org/docs/17/sql-createpolicy.html)。

项目发现仅允许读取当前主体在选定 tenant 的自身 project membership；模型/分支/草稿/revision 仍必须选择明确 project。应用运行角色沿用 M05 授权，无新增私有表权限；浏览器/Supabase anon 不能获得服务器连接。真实 Supabase 直写/远端迁移未运行，受控发布路径使用本机真实 PostgreSQL 草稿验证。

## 本地示例

先按 [security.md](security.md) 完成受控迁移、运行角色授权和本地主体 bootstrap，设置应用 FEA_DATABASE_URL，再运行 uvicorn。以下从 backend 目录执行；使用 synthetic 悬臂 fixture，不读取真实客户模型。变量承载凭据，勿打印 headers/session/token。

```powershell
$feaSession = Get-Content .fea-data/local-session.json -Raw | ConvertFrom-Json
$feaHeaders = @{ Authorization = 'Bearer ' + $feaSession.token }
$feaApi = 'http://127.0.0.1:8000/api/v1'
$feaProjectBody = @{ tenant_id = $feaSession.tenant_id; name = 'Publication example' } | ConvertTo-Json
$feaProject = Invoke-RestMethod -Method Post -Uri "$feaApi/projects" -Headers $feaHeaders -ContentType 'application/json' -Body $feaProjectBody
$feaPrefix = "$feaApi/projects/$($feaProject.project_id)"
$feaCreated = Invoke-RestMethod -Method Post -Uri "$feaPrefix/models" -Headers $feaHeaders -ContentType 'application/json' -Body '{"name":"Cantilever","dimension":2}'
$feaBranch = "$feaPrefix/branches/$($feaCreated.branch.branch_id)"
$feaPayload = @{ source_profile = 'canonical-si/1'; source_document = (Get-Content examples/canonical/cantilever.json -Raw); base_revision_id = $null }
$feaDraft = Invoke-RestMethod -Method Post -Uri "$feaBranch/drafts" -Headers $feaHeaders -ContentType 'application/json' -Body ($feaPayload | ConvertTo-Json -Depth 10)
$feaPayload.draft_id = $feaDraft.draft.draft_id
$feaPayload.draft_etag = $feaDraft.etag
$feaHeaders['If-Match'] = $feaCreated.etag
$feaPublished = Invoke-RestMethod -Method Post -Uri "$feaBranch/revisions" -Headers $feaHeaders -ContentType 'application/json' -Body ($feaPayload | ConvertTo-Json -Depth 10)
$feaRead = Invoke-RestMethod -Uri "$feaPrefix/revisions/$($feaPublished.revision.revision_id)" -Headers $feaHeaders
$feaPublished.revision | Select-Object revision_id, content_hash, validation
```

这组请求顺序已由真实鉴权 HTTP 集成测试覆盖；本说明中的 PowerShell 客户端脚本未单独启动常驻服务运行。当前没有 frontend 登录/保存 UI 接线、真实云验证或 Linux 运行证据。
