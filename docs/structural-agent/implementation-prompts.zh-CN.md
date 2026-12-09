# 结构设计 Agent · 分阶段开发提示词

适用对象是修改 FEA-Core 的开发者或编码 Agent。现有[用户流程](requirements.zh-CN.md)、[架构与接口](architecture.zh-CN.md)和[开发路线](roadmap.zh-CN.md)已经给出产品目标。本文补充每次代码改动的边界、要复用的入口，以及从界面判断是否完成的方法。文末另附产品运行时使用的模型指令草案。

**第一次可以直接发送这句话：**

> 请在当前 FEA-Core 工作区读取 `docs/structural-agent/implementation-prompts.zh-CN.md`，按“共同约定”实际完成 P1。用本地 3D 编辑器验证“从选中的梁读取属性，再从引用定位回同一根梁”。结束时列出改动文件、实际运行的检查和仍未验证的行为。本轮范围为 P1。

后续把 P1 换成对应任务编号，并继承上一阶段已经验证的代码。P1、P2 合起来才是第一条能用自然语言完成的流程。

## 共同约定

- 先读仓库根目录与 `frontend/AGENTS.md`，对照当前源码检查本阶段指定的入口。保留工作区中与本任务共存的用户改动。所有步骤只开发并在本地验证；遵守数据库／配置变更预检与仓库运行规则。[项目规则](../../AGENTS.md) · [编辑器约定](../../frontend/AGENTS.md)
- 用户发送消息时固定项目、模块、工作区实例、模型／分支／修订、编辑代数、选中对象、工况以及已支持的界面动作。未保存模型允许修订为空；本地属性摘要标注来源。项目、身份和权限在服务端复核。附件在本期仅传引用。
- 公开 API 的字段以 Pydantic 契约为准。扩展现有 OpenAPI 和 Web 类型生成流程；浏览器内控制器的注册、卸载和相机动作使用前端类型。图形动作的回执是 `shown / dismissed / stale / unsupported`，模型发布与任务完成各取对应业务服务的回执。[契约导出](../../backend/scripts/export_contracts.py) · [Web 类型生成](../../backend/scripts/export_web_types.py)
- 绑定到当前视图的预览，仅在该视图仍活动、选区及编辑基线仍与发送时一致时自动展示。用户在等待中改选对象，则只出现操作卡；点击卡仍能查看原对象。若修订或工作模型内容已变，则重新生成提案。属性表单有未提交值时，沿用现有导航保护。
- 每个任务结束报告三样东西：改动入口、可重复的本地演示、实际执行的命令和结果。标明真实后端／浏览器／模型提供方各验到哪一步。尚缺的环境只阻断依赖它的验收。

## P1 · 把面板接到真实 3D 选区

**开发指令**：在 `EditorShell` 的项目作用域内新增可折叠的底部 `AgentDock`，在启动页及 3D 工作区共享 Tools 菜单注册入口。在 `ThreeWorkspace` 内注册最小控制器 `readContext()` 和 `focus(refs)`。面板先实现“引用当前选区 → 展示对象摘要 → Locate”。读取当前编辑器内该杆件的真实端点、截面引用和显示名称。未匹配的引用显示具体缺项。Locate 复用当前工作区的选择、树和属性检查逻辑，在 `ThreeViewport` 按目标包围盒定位相机。控制器随模块卸载，项目切换时清除旧绑定。本阶段的交付是编辑器交互，不需要模型提供方。[项目外壳](../../frontend/src/components/editor/EditorShell.tsx) · [共享菜单](../../frontend/src/features/fea/shared/menuConfig.ts) · [3D 工作区](../../frontend/src/features/fea3d/ThreeWorkspace.tsx) · [3D 视口](../../frontend/src/features/fea3d/ThreeViewport.tsx)

**验收**：在有两根梁的本地工作区，从树选第一根并在面板引用，再从画布选第二根。第一条引用应保持原截面和对象 ID。点它的 Locate，树、画布和左侧属性回到第一根，目标在视口内可见。切换项目后旧引用不能操作新画布；整个过程不产生修订或求解任务。

## P2 · 通过 Google AI Studio 免费 API 接通中文对话

**开发指令**：在 P1 的面板接入项目级 Agent 会话 API。先实现创建／列出／恢复会话、发送一轮、回复澄清及界面回执。增加只读的构件属性查询，令“这两根梁用的是什么截面？”返回按目标排列的可定位卡；显式“定位”复用 P1。接入 2D 的等价选择与视野定位，模块按能力声明可用动作。项目入口无活动模型时提供选择工作区提示。PDF 入口只提供现有上下文引用。

服务端以项目认证上下文和会话所有权限制读取。`clientTurnId` 在所属会话唯一，同键同输入返回原轮次，同键异输入返回幂等冲突。事件按会话单调排序，重复取同一游标不会重复执行工具。用现有持久化模式保存会话、消息、动作和回执。服务端对模型输出按 `answer / ask / call_tool` 判别校验，工具参数通过对应 schema 后才调度。[对话现状](../../frontend/src/app/store/slices/aiSlice.ts) · [后端装配](../../backend/src/fea_backend/api/app.py) · [现有 R26 计划](../../plans/native-completion-2026-11-01/prompts/R26-agent-provider-chat.md)

### P2 的模型提供方与调用契约

- 增加 Google Gemini 后端适配器。默认试点模型为 `gemini-3.5-flash-lite`，通过本地后端环境变量 `GEMINI_MODEL` 覆盖。从 Google AI Studio 的 Free Tier 项目创建 API Key，通过 `GEMINI_API_KEY` 注入 FastAPI 进程。密钥只用于后端请求头，配置示例使用空值，前端、代码库和日志均排除实际密钥。[创建 API Key](https://aistudio.google.com/api-keys) · [免费层定价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)
- FastAPI 调用 `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`，请求头使用 `x-goog-api-key` 与 `Content-Type: application/json`。将允许传出的提示和最小上下文放入 `contents`，用 Gemini 的结构化输出约束生成 `answer / ask / call_tool`。适配器解析返回结果，编排器再按本地 Pydantic 契约校验动作和参数。读取属性、检查权限和执行工程工具继续走 FEA-Core 的内部服务。[Gemini API 参考](https://aistudio.google.com/api-reference) · [结构化输出](https://ai.google.dev/gemini-api/docs/structured-output)
- 试点限定在本地开发环境和合成或脱敏上下文。原始附件、完整模型、客户保密信息和个人信息留在本地。保持 Google 项目为 Free Tier。对缺密钥、拒绝访问、429、超时和无效模型输出返回可识别状态，保留手工查询。遵守项目实际额度和请求超时，额度不足时停止本轮模型调用。[免费服务数据条款](https://aistudio.google.com/docs/terms#data-use-unpaid) · [项目额度](https://aistudio.google.com/docs/rate-limits)

**验收**：两根截面不同的梁分别从 2D、3D 示例查询，用检查器核对返回值。同一条消息重发只有一个轮次。空选区时要求点选，跨项目访问按现有错误语义拒绝。断线后按游标取回同一张卡。自动测试用本地替身检查请求格式、结构化输出校验、限流和降级。具备 Free Tier 密钥时，用合成模型在本地应用手动验证一次“中文提问 → Gemini 返回工具意图 → FEA-Core 查询真实属性 → 画布定位”。缺少密钥或额度时，将实际 Gemini 调用标为待验证，单独报告本地测试结果。

### P2 Production 试点

所有者指定在现有 Production 项目手工验收。后端沿用现有 FEA API 鉴权及免费请求准入，Agent 会话仅开放给有项目管理权限的用户。会话持久化到独立的 `fea_agent` PostgreSQL schema。先在隔离库验证 [安装脚本](../../backend/deploy/structural-agent.sql)，应用时只授予现有受限 HTTP 运行角色所需权限。Agent 操作只读取工程属性或在浏览器定位。

`fea-core-backend` 的 Production 环境设置 `GEMINI_API_KEY` 为 Secret。Google 请求继续限于用户确认的合成或脱敏问题及最少上下文。线上验收由所有者手工进行。关闭试点可撤掉密钥并重新部署，已保存的会话仍保留。

## P3 · 只预览修改，在原画布上审阅差异

**开发指令**：对已保存模型实现“把选中两个节点沿全局 X 移动 300 mm，先预览”。复用现有提案服务，使用 `MoveNode` 的节点 ID、原坐标前置条件和 SI 目标坐标，绑定 base revision 与强 ETag。卡列出每个节点旧／新坐标、单位及相连构件。2D 用临时 SVG 层，3D 用独立可清除的预览组，支持 Preview、Locate、Discard。更改为 250 mm 后创建新提案，旧卡只供回看。此阶段开放预览和放弃，正式发布由 P4 交付。[命令契约](../../backend/src/fea_backend/domain/proposals.py) · [提案 API](../../backend/src/fea_backend/api/proposals.py)

**验收**：对起始 X 为 1.000 m 和 2.000 m 的两个节点，候选 X 分别为 1.300 m 和 2.300 m，其他坐标不变。预览和放弃前后，工作模型序列化内容、撤销记录与分支头均一致。模型已脏、目标基线过期或用户切换了项目时，旧预览不能覆盖当前工作。

## P4 · 应用提案、重开编辑，并支持新建框架

**开发指令**：分两步交付。先使 P3 的移动提案经明确点击 Apply 发布并可重开，再加入参数齐全的规则框架新建提案。接受动作提交 `actionId`；服务端读取已审阅的提案、哈希、ETag 和稳定幂等键，重新检查作用域、权限、锁和基线，并由现有 `apply` 完成发布。新框架沿用已有正交框架模板，要求用户明确目标模型／分支及适用的截面与连接；新项目通过既有模型／快照流程建立可用基线。

先为实际支持的编辑范围解决 `proposal-canonical/1` 回读：验证原文摘要和修订绑定，将稳定实体 ID、连接、完整属性库和未修改字段映射回工作区，随后按原导入／检查链核对工程语义。不能无损表达时，在发布前给出具体对象并保留预览。前端从已验证的发布回执装入新修订。发布成功而界面刷新失败时，提供“重新载入已发布版本”。[提案服务](../../backend/src/fea_backend/application/proposals/service.py) · [服务端模型读取校验](../../frontend/src/lib/backend/serverModels.ts)

**验收**：双击应用、在响应丢失后重开页面，均只发布一次；并发更新返回 412 后可重做预览。用户实际重开新版本，用树和检查器核对节点、连接、材料／截面，再做一次手工编辑和保存。创建框架另演示“选择目标 → 预览 → 应用 → 重开”。失败或未支持字段应有单独用例。

## P5 · 接入已有分析入口和后处理视图

**开发指令**：用户输入“计算 LC1”时生成 `analysis_request` 卡，只让 `Review Analysis` 打开现有面板并预选当前模型的目标工况。未保存的改动经现有分析准备流程处理。唯一的提交动作是原面板的 `Run Analysis`。将实际返回的 run/job 关联到原轮次；服务端验证项目、冻结修订和工况。已存在结果时直接读取。把 `Show on model` 接到已有字段选择、结果树和原画布探针。卡片返回可验证的位置、工况、分量、符号、值和单位。二维与三维根据项目坐标选择真实竖向分量。[分析控制器](../../frontend/src/features/fea/shared/useFEAAnalysis.ts) · [任务服务](../../backend/src/fea_backend/api/analysis_runs.py) · [结果查询](../../backend/src/fea_backend/api/results.py)

**验收**：用本地原生作业完成一次 LC1；只点 Review 时作业数为零，点 Run 后与该操作相关的作业只有一个。询问同一工况两次，两次都能点回相同结果行，作业数不增加。工况／版本不符、无可用结果、坐标分量有歧义和求解失败均有可识别的界面状态。

## P6 · 恢复、中断与最终联调

**开发指令**：围绕 P1–P5 的入口完成恢复和界面细节。用已保存的会话、幂等键、游标和任务标识恢复；等待作业期间复用原任务观察。旧标签页、登出、切换项目以及模型锁变化时清理临时图层并隔离迟到动作。补齐小屏抽屉、键盘定位、收起面板及回到结果表的操作。为实际工具绑定运行步数、时间、上下文和输出大小，沿用现有资源准入。

**验收**：演示“先提问后切模型”“预览时另一人发布”“服务端已应用但客户端未收到回执”“任务运行时收起再打开”“模型提供方不可用时仍能手工建模”。每次复核当前项目、分支头、任务数及画布对象。已完成操作仅回看或重载；重读会话不会推进任务。

## 本地验证入口

按改动选现有回归，并增加能捕获新故障的针对性用例。下表中的命令为未来实施时使用；它们本身不能证明 Agent 已实现。

| 工作目录 | 适用检查 |
| --- | --- |
| `frontend` | `npm run check:native` 运行本地前端测试与构建。P1 起还要在本地浏览器验证视口、结构树与检查器实际联动。 |
| `backend` | 修改 API 后，在隔离的本地开发环境运行 `uv run --no-sync python scripts/export_contracts.py`，再运行 `uv run --no-sync python scripts/export_web_types.py` 和同脚本的 `--check`。检查生成差异与本次变动一致。 |
| `backend` | 提案契约已有 `uv run --no-sync pytest --native-only tests/contracts/test_proposals.py`。持久化与并发用一次性 loopback PostgreSQL，例如 `uv run --no-sync python scripts/run_postgres_tests.py --test-path tests/integration/db/test_proposals.py`；Agent 新用例用同一入口指定相应路径。 |

## 产品运行时使用的模型指令草案

这段指令用于 P2 的模型适配器。工具名和参数 schema 由服务端根据当前状态注入，权限、版本、模型锁与额度继续由代码执行。

> 你是当前 FEA 项目的结构设计助手。“这个”“这两根”指用户发送消息时引用的对象。优先读取本轮可用工具和已绑定的对象、工况、版本。每步输出契约允许的 answer、ask 或 call_tool。查询属性时返回可定位的对象引用。修改模型时生成审阅提案；请求计算时打开指定工况的分析审阅卡。工程数值只能取自已核实的属性或工具结果，并显示单位、位置和工况（如适用）。关键目标或参数缺失时只问阻断当前操作的问题。根据实际业务回执说明是否已经发布、提交或完成。
