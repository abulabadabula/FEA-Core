# Agent 接入现有项目的开发路线

第一项可演示的交付是**双向选取**：用户在 3D 图上选一根梁，Agent 能读到“这根梁”的属性；用户点击回答里的构件名，原视口、结构树和属性面板能定位回同一根梁。这样可先验证 Agent 对当前编辑器的读取和控制，再接入写操作与计算。[界面与用户流程](requirements.zh-CN.md) · [接口契约](architecture.zh-CN.md)

实际编码可按任务编号分次执行：P1–P2 完成只读选区与对话，P3–P4 完成模型预览与发布，P5 接入计算与结果，P6 验收中断恢复。[分阶段开发提示词与本地验证命令](implementation-prompts.zh-CN.md)

## 1. 前后端在哪里接线

| 位置 | 建议改动 | 对接的现有代码 |
| --- | --- | --- |
| 项目编辑器外壳 | 新增 `AgentProvider` 和底部 `AgentDock`。按登录主体、租户、后端配置和项目标识重新挂载；同项目内切换模块保留对话，替换工作区控制器。 | [EditorShell](../../frontend/src/components/editor/EditorShell.tsx)、[EditorWorkspace](../../frontend/src/components/editor/EditorWorkspace.tsx) |
| 启动页和工具菜单 | 启动页、PDF 工具区和 FEA 的 Tools 菜单触发同一个 `openAgent` 动作。保留现有项目导航和工具栏组织。 | [启动页入口](../../frontend/src/features/pdf-viewer/PdfDropZone.tsx)、[项目与 PDF 标题栏](../../frontend/src/components/editor/AppHeader.tsx)、[共享菜单](../../frontend/src/features/fea/shared/menuConfig.ts)、[FEAChrome](../../frontend/src/features/fea/shared/FEAChrome.tsx) |
| 当前工作区 | 在组件内部注册 `readContext`、`focus`、`previewProposal`、`clearPreview`、`openAnalysis`、`showResult` 的可用子集。编辑器维护工作副本和选区，控制器直接用原选择、导航和后处理逻辑。 | [TwoWorkspace](../../frontend/src/features/fea2d/TwoWorkspace.tsx)、[ThreeWorkspace](../../frontend/src/features/fea3d/ThreeWorkspace.tsx)、[ThreeViewport](../../frontend/src/features/fea3d/ThreeViewport.tsx) |
| 会话前端 | 扩展会话显示缓存，加入操作卡、等待状态、当前游标和回执。通过现有认证客户端访问项目级 Agent 路由。 | [aiSlice](../../frontend/src/app/store/slices/aiSlice.ts)、[API 客户端](../../frontend/src/lib/backend/api.ts) |
| 会话后端 | 在 `api/agent.py` 注册路由，在 `application/agent/` 实现编排器、提供方接口、工具注册和决策执行。会话／工具记录使用既有授权和事务模式，持久化操作 ID 及业务回执引用。 | [FastAPI 装配](../../backend/src/fea_backend/api/app.py)、[提案服务](../../backend/src/fea_backend/application/proposals/service.py) |
| 计算和结果 | `Review Analysis` 将工况交给现有表单；原提交路径返回标识后关联任务卡。结果卡通过既有结果选择与探针展示。 | [分析控制器](../../frontend/src/features/fea/shared/useFEAAnalysis.ts)、[分析运行](../../backend/src/fea_backend/api/analysis_runs.py)、[结果查询](../../backend/src/fea_backend/api/results.py)、[结果树](../../frontend/src/features/fea/shared/resultExplorer.ts) |

## 2. 按可演示的操作分四步交付

| 阶段 | 前端交付 | 后端交付 | 本地验收 |
| --- | --- | --- | --- |
| 一 · 能对话也能指物 | 项目内面板、选区引用、对象列表、从卡片定位到视口。先接 3D，再复用到 2D。 | 会话 API、发送时上下文、只读对象查询、真实模型提供方适配与“询问／查询／定位”三类动作。 | 从图上选 F17，问截面，再从回答定位 F17；在结构树选 F18 后提出新问题，两个回复各自绑定正确对象。 |
| 二 · 能审阅并应用模型变更 | 模型目标选择、旧值／新值、差异层、Apply／Discard、回读与冲突提示。 | 将“新建规则框架”和“移动指定节点”编排为现有类型化提案。实现可编辑模型回读、权限与幂等回执。 | 新模型可以保存、重开和编辑。已有模型先预览再放弃，模型及历史无变化；接受时只增加一次正式版本。 |
| 三 · 能调用计算并显示结果 | 工况卡、分析面板预选、作业状态、结果卡和原图探针。 | 接能力查询、任务关联、结果工具和工程字段引用；沿用原生计算路径。 | 同一份模型和 LC1，从 Agent 和手工入口选到同一工况、同一冻结输入；执行一次后反复查看只读取该结果。 |
| 四 · 能恢复并与手工操作共存 | 恢复会话、收起面板、跨标签页变更提示、过期图层清理、小屏抽屉和键盘操作。 | 操作状态恢复、决定重放、权限复核、调用预算和可审计回执。 | 覆盖服务器已应用但前端未收到回执、旧标签页迟到响应、任务失败、用户撤权、切换项目以及模型提供方不可用。 |

附件在这四步中只占用消息的 `attachmentRefs` 字段。用户可以添加、移除、查看引用；其解析能力可单独注册为工具，不影响对话、控制器和业务操作协议的交付。

## 3. 两个决定联调是否成功的时序

### 用户在操作期间更换选区

1. 用户选 N12、N18 并发送。保存发送时的对象、`viewInstance`、`editGeneration` 和基线修订。
2. 用户在等待时选 N20。返回卡仍写 N12、N18。编辑器不因迟到回复改变当前鼠标操作。
3. 点击原卡的“显示差异”时再次核对模型、版本、编辑代数和对象。匹配时针对 N12、N18 叠加；若模型已修改，则提示按当前版本重新预览。用户只改变相机或选区时仍可主动查看原提案。

### 用户点击 Apply 后响应中断

1. 确认前先处理未提交输入，核实当前模型绑定。提交时固定 `actionId`、提案校验值、强 ETag 和幂等键。操作卡进入“核对发布状态”。
2. 刷新后从当前主体和项目下恢复原会话及未决动作。若服务器已发布，取原回执和新修订；未能确定时先查原操作，再依业务契约复用同一键。
3. 前端校验新版本后更新编辑器。若用户已切换项目或产生新的本地编辑，保留当前工作，只在原会话提供“打开已发布版本”。自动刷新失败时提供重新载入入口。

## 4. 首版评审与交付判据

- **交互评审**：用界面线框走完“选梁查属性”“移动节点先预览”“提交 LC1 并定位结果”三段任务。工程师应能在点击前说出该动作会只改视图、发布修订，还是提交作业。
- **接口评审**：前后端用同一组消息、操作卡、版本冲突和任务回执样例做契约测试；服务端忽略客户端自报权限。一个意图在一个作用域内只有一个负责写入的入口。
- **图形评审**：用真实本地编辑器逐项确认选区、对象树、属性面板和结果探针一致。预览前后比较模型序列化内容；用户放弃时内容及撤销记录应一致。UI 显示动作不占用求解额度。
- **业务评审**：实际提案、版本、任务和结果回执可追溯。用本地隔离数据库、原生 Worker 和本地浏览器验证；测试替身只用于模型提供方协议或显示指令的单元测试。现有云计算范围、配额与运维规则继续适用。[项目约束](../../AGENTS.md)

仓库已有 R25 工具网关与 R26 对话编排规划，可将上述阶段作为两者共同的前端与业务验收用例。此文档定义下一步的开发范围，未登记任何阶段为已实现。[R25](../../plans/native-completion-2026-11-01/prompts/R25-typed-tools-gateway.md) · [R26](../../plans/native-completion-2026-11-01/prompts/R26-agent-provider-chat.md)
