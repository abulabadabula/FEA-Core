2026-11-07 R12-S3: freeze modal dependency hash and explicit optional coverage policy before execution. Preserve source mass definitions, SI units and mass/projection/density checks. Coverage is a business publication criterion over independently verified mass ratios, separate from numerical quality. Parent/child mass evidence must match frozen hashes/contributions; reject policy never publishes an insufficient result. Read frozen context/contributions through private/no-store bounded queries. Verify references on the server against actual target revision/input/hash lineage and current source fingerprint; a returned reference is not authorization for future operations. R14/R15 must reauthorize and recheck actual frozen parameters on use. Draft/source/job/identity changes and failed reads invalidate client verification; failed protected reads clear modal geometry. Never infer g/mass or missing channels. No solver kernel, tolerance, migration, queue, artifact or dependency changed. [S3 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R12-S3.md).

2026-11-07 R12-S2: new modal plans/results freeze actual compiled geometry and physical DOF identities, FE/input/original-source mapping and rigid links. Child mapping/checksum must match the frozen plan before publication. Read through the authorized private/no-store bounded modal-geometry route; never compile substitute geometry in a query or in JS. Legacy headers without mappings retain only strict source-node fallback. Missing XYZ channels remain refused. Reauthorize probes and clear stale views on cancellation/failure/revocation/deletion. Geometry is not a static result or physical displacement. No new artifact, migration, queue, dependency or numerical-kernel change. Overall R12 remains PARTIAL; next full mass/contribution/coverage/dependency interaction. See [S2 scope/evidence](../plans/native-completion-2026-11-01/implementation-notes/R12-S2.md).

2026-11-06 R12-S1 client constraints: modal view geometry comes from the frozen job revision plus a complete, bounded, provenance-checked mode. No static ResultField conversion, invented XYZ channels, FE interpolation or client reimplementation of compiled rigid-node geometry. Refuse unknown compiled/mesh nodes until authoritative mapping exists. Keep float64 probes separate from float32 display buffers; reauthorize probes and clear stale views on failed/cancelled/scope-changing reads. Playback/phase are display controls. Overall R12 remains PARTIAL; see [R12 note](../plans/native-completion-2026-11-01/implementation-notes/R12.md).

2026-11-06 R11-S3 constraints: preserve optional 3D `model.modalAnalysis` in source/history/import/export and validate explicit SI mass references. Never infer mass or gravity, strip canonical dynamic definitions, or override an approved mesh compiler policy. Use the authorized no-store result descriptor and frozen provenance for result routing; modal shapes have translation unit 1 and rotation unit 1/m, never physical static displacement. Keep existing queues, retry keys and UI layout; failed reads/job changes clear stale amplitudes. Selected Windows/local minimum UI is verified; R02 reliability/R12 full animation and other platform/scale qualifications remain open. See [modal contract](docs/modal-production.md).

R10 integration (2026-11-05): the bounded Cartesian generator freezes source/opening parameters, member spans, group/pier descendants and separate source/FE/render mappings in the existing private mesh artifact. Planning and the native isolated Worker replay it; shell/connected result normalization retains its binding and original-object sampling identity. The left workflow requires source-scoped preview, explicit approval and frozen-plan review. No FE kernel, migration, lock or second queue changed. See [Cartesian mesh contract](docs/native-cartesian-mesh.md). R02 cold-start/long-session reliability remains PARTIAL.

R09 client integration (2026-11-05): the existing 2D SVG and 3D camera/viewport receive read-only geometry from the frozen job revision and bounded static query rows. A shared loader/control/probe path preserves float64 values, source/FE sampling identity, explicit local axes, availability and server extrema scope. Abort/generation guards bind identity/project/job/result/revision. No new server route, array format, migration, dependency or FE recovery is introduced; existing lifecycle ownership remains. See [static viewer](docs/static-result-viewer.md). The declared Windows static viewer scope is verified; platform/reliability limits remain.

2026-11-05 R08 增量：静力fields由逐行JSONL写入改为有界NPY2 float64块和可信目录，全部位于一个现有fields_artifact中，复用原子三artifact发布、私有Range、GC/备份关系。查询按字段/工况/源与FE实体/站点/mesh/积分点/坐标界筛选；新增目录/单块端点，原queries可协商有界二进制并兼容JSON。旧结果继续按JSONL读取；客户端执行SHA/浮点解码、取消及需重新授权的版本缓存。无新增依赖、迁移或数值内核理论；详见[索引结果](docs/indexed-results.md)。本步Windows静力范围已验证，R02可靠性缺项和动态/大型工程/云/Linux边界保持。

# 2D / 3D FEA 后端功能与架构设计

2026-11-05 分析诊断增量：HTTP ErrorIssue 保留 error/warning/info 严重程度，在最多 32 条的错误响应中先保留阻断错误，再保留警告/信息，避免目录保留通知掩盖实际缺参。前端折叠未使用截面通知，并对缺少 J 提供单位、来源和编辑入口说明；不改变导入合法性、材料/截面值或求解算法。

2026-11-05 R07 增量：前端source显式映射空间参考、端部偏心/完全刚性长度、带basis有效刚度和building stories/drift_pairs/piers，复用既有native-connected-3d、一次仿射约束和正式revision/plan/Worker/查询。给定支座位移规范化后，CLI以冻结compiler设置重编译，保留原完整性门禁。后端应用增量仅importer与CLI，无新schema、依赖、迁移、路由或数值理论；原节点/弹性面、楼层切面、墙肢接口与逐分量控制点在结果中保留来源。见[空间建筑静力工作流](docs/connected-static-workflow.md)及[R07记录](../plans/native-completion-2026-11-01/implementation-notes/R07.md)，不扩大R02可靠性或几何/工程规模边界。

2026-11-05 R06 增量：source importer把可选shell `kind/coordinateSystem`映射至现有surface_traction/normal_pressure，旧无字段项目继续全局牵引。二维体力与三维面力的唯一SI转换分开，复用原revision/plan/PG队列/独立Worker与数值child/质量/发布查询；无新路由、迁移或内核理论。左检查器编辑共享面截面，结果浏览显示冻结积分点/轴/上下表面及缺失DOF。见[当前面工作流](docs/surface-static-workflow.md)与[R06记录](../plans/native-completion-2026-11-01/implementation-notes/R06.md)，几何/物理边界及R02可靠性缺项不扩大。

2026-11-04 R05 增量：既有前端 source profile 可选显式全局 gravity（m/s²）、二维 massDensity（kg/m³）及 local RZ 端释放；沉降留在冻结 compiler settings，静力组合沿既有 case DAG。复用原 HTTP/PG/Worker/共享质量，不新增同步求解路径或迁移。最终发布事务在持锁后拒绝 cancel_requested，避免已提交取消被成功发布覆盖；COMMIT replay 与 fence 仍按既有精确绑定检查。当前范围/证据见 [梁工作流](docs/frame-static-workflow.md)和[R05记录](../plans/native-completion-2026-11-01/implementation-notes/R05.md)；R02 Windows 访问冲突、Linux运行和云验收不因本步关闭。

2026-10-31：新增本地数值子阶段，包含模态Newmark时程、双线性串联端铰、平面应力
J2金属分层厚壳、推覆与材料非线性直接积分。复用编译/MPC，生产HTTP/Worker/query
尚未开放新分析；小应变固定几何，未耦合P-Delta及RC损伤。见
[契约](docs/native-inelastic-3d.md)与[实施记录](implementation-notes/M28-native-inelastic.md)。

M24 第三步（2026-10-29）：connected `/3` 增加冻结的 building 定义和独立楼层/
墙肢静力汇总。复用已有计划、结果查询与隔离发布，无新业务路由或数据库迁移。
见 [契约](docs/building-static.md) 与 [实际进度](implementation-notes/M24-building-static.md)。

M24 第二步（2026-10-29）：`native-connected-3d` `/2` 增加显式构件有效刚度
和有效 Ay/Az 的 Timoshenko 静力；独立柔度积分核对 K/f/转角与连续能量。
截面几何、自重和 EB 默认保留，质量/动力、P-Delta 未因本阶段开放。
契约和实际证据见 [当前记录](implementation-notes/M24-effective-timoshenko.md)。

M23 几何扩展（2026-10-29）：显式新 policy 加入 CST 三角膜和一般凸平面
Q4/MITC4，独立映射梯度/协变剪切、一致面荷载和1/4/9点拓扑身份；仍为
Cartesian 平面，Adini 不推广。旧 policy/默认 reject、其他业务与前端保留。
当前范围和并发运行时未验项见[后续说明](implementation-notes/M23-planar.md)。

M23 后续增量（2026-10-29）：`native-shell-3d` 扩展独立 Q4 膜、非协调
Kirchhoff–Adini 薄板、Q4+Adini 薄壳；新显式 policy 保留旧 MITC4 policy 的范围。
实际 DOF 子空间、一致力/矩荷载、4/9 点和不同输出分别处理；原稀疏系统、独立
质量与冻结生产路径共用。见 [ADR 0012](docs/adr/0012-native-rectangular-surface-behaviors.md)
及 [契约](docs/native-surface-behaviors.md)。下文“三种 behavior 未开放”是此前阶段记录。

M23 当前增量（2026-10-28）：继续自有三维内核，新增独立 `native-shell-3d`
矩形 MITC4 壳/空间 EB 梁统一静力路径。显式 compiler shell policy 激活物理五
DOF，明确面牵引/法向压力/壳自重、局部 Gauss 膜力/弯矩/剪力与上下表面应力，
独立重建 K/f 检查后沿用原 Worker/发布/查询。默认仍拒绝壳，非矩形/翘曲/任意
斜面和其他 behavior 不混用该单元。见 [ADR 0011](docs/adr/0011-native-mitc4-cartesian-shells.md)、
[契约](docs/native-shell-3d.md) 与 [M23 note](implementation-notes/M23.md)。
此前 M23 未启动/壳关闭描述保留为先前阶段历史；Timoshenko 生产与动力另验。

M24 当前增量（2026-10-28）：用户已要求恢复自有三维内核。独立 `native-3d`
复用 canonical SI 编译、冻结计划/Worker 与共享结果质量接口，提供已验证的
空间 EB 线性静力子集；raw 使用 `fea-native3d-raw/1.0` 与明确原生截面符号。
Pynite 保留作可选对照与历史计划兼容。仅新增数学模块及必要后端接线，前端及
其他业务逻辑不改。见 [ADR 0010](docs/adr/0010-native-spatial-frame-kernel.md)、
[契约](docs/native-3d.md) 和 [M24 note](implementation-notes/M24.md)。Timoshenko
生产/空间 MPC/壳/动力未开放；下方 M24 延期表述为此前阶段记录。

状态：供审阅的目标设计。设计日期：2026-10-22；实施进度更新：2026-10-28。

实施进度以 [implementation-status.md](implementation-status.md) 和 [开发日志](development-log.md) 为准。M20/M21首期二维范围保持READY_FOR_REVIEW。M22整体PARTIAL；二维Equal/XY diaphragm/Body离线与生产，以及原模型连接发现/既有adapter边界核验子阶段READY_FOR_REVIEW（非ACCEPTED）。新增14个连接profile、只读鉴权revision报告API/SDK/CLI，区分共用DOF、独立转角、局部释放和不同ID重合候选，不自动修改模型。1475完整普通（JUnit416.558秒）通过；196项真实PG17.11专项跨两轮覆盖：首轮30分钟超时前151项日志通过，剩余45项补跑全部通过（尾轮JUnit329.807秒），不是196项单轮全绿。70前端+5API示例/local构建通过；首次386收集/190 deselected，尾轮341 deselected，browser未收集。七组独立解析实际求解/安装CLI和五组关闭边界通过，十项新真实PG验证含检查期间撤权和无分析副作用；210源双目标strict mypy/Ruff340文件、199schema/45路径/234TS、base31/full52及67包锁通过。Body数学/独立质量/共享后处理及Pynite engine源码pin保持；报告不选择求解器或认证稳定性。空间MPC、MPC+plane/shell/solid、混用/重叠组及未验组合继续关闭；下一M23精确formulation评估/ADR，实际壳能力另验。3D仍PyniteFEA3.2.0，自有M24延期，G1/G2及既有未验平台/云/S3边界保持。见[连接note](implementation-notes/M22-connections.md)、[契约](docs/connections.md)及[回执](examples/connections/acceptance.json)。其余正文为目标设计。

本文基于当前仓库和公开上游文档编写。文中的 API、数据库表、Python 包、命令和能力矩阵均为拟定契约，不表示当前服务已经存在。已有的个人后端代码未包含在此 checkout 中；后续接入时应先盘点和适配，再决定重构范围。

配套文档：[Agent.md](Agent.md) 定义后端开发约束、运行时 AI Agent、智能建模和结构优化工作流。

## 1. 建议与总体目标

将系统建设为“结构计算平台”：前端和外部程序提交有版本的模型，后端读取已保存的模型快照，验证并生成计算计划，通过明确能力的求解器执行，持久化结果后提供查询与可视化数据。AI 使用同一套受权限和预算约束的 API。

建议优先确定以下设计：

1. **API 与计算进程分离**：FastAPI 负责鉴权、模型、计划、任务和结果接口；独立 Python Worker 承担网格、求解、后处理与优化。不能让一次 HTTP 请求占用整个求解生命周期。
2. **模型版本不可变**：计算绑定 `model_revision_id`，读取数据库中的确定版本，不能计算过程中读取不断变化的“最新模型”。材料、截面、函数和分析参数必须一并冻结。
3. **统一数据契约，保留物理差异**：2D 与 3D 共用项目、模型、任务、结果服务；平面应力、平面应变、梁、壳、实体各有明确 formulation，不把所有对象强行转换成同一种单元。
4. **领域模型独立于求解器**：自有 NumPy/SciPy 内核作为长期基础，Pynite 作为框架分析的早期接入和对照，FEMaster 作为可选高级引擎；公共 API 不暴露库内对象。
5. **结果分层返回**：数据库保存任务和小型摘要，对象存储保存大规模数值数组；前端先取 summary/manifest，再按工况、对象、分量、时间步请求切片。
6. **云端与本地共用业务逻辑**：第一阶段采用 PostgreSQL 持久任务队列，减少 Redis 等必装服务；本地 PostgreSQL + 文件存储，云端 PostgreSQL + 私有对象存储。达到吞吐瓶颈后再引入独立消息代理。
7. **AI 提供意图和修改提案，确定性服务负责计算**：自然语言不能直接成为 Python、SQL 或 shell 指令。AI 不得虚构求解结果，不得绕过模型验证和功能兼容性检查。

首期以可验证的线弹性静力计算闭环为交付目标，同时保留模态、二阶、反应谱、时程、智能建模和优化的扩展边界。

## 2. 当前仓库事实与迁移缺口

### 2.1 已有内容

| 位置 | 已核实的现状 | 后端影响 |
| --- | --- | --- |
| `backend/README.md` | 后端目录预留，未见应用、依赖清单或求解代码 | 本文是规划，不能宣称已经 API 化 |
| `frontend/src/features/fea2d/model.ts` | `version: 1`；节点 UX/UY/RZ、frame 的 E/A/I、三角或四边形 area | 需保留 frame 与 plane continuum 的不同自由度 |
| `frontend/src/features/fea2d/definitions.ts` | 模式、工况、组合、动态函数及面单元定义 | 部分分析定义存在不代表求解能力存在 |
| `frontend/src/features/fea3d/model.ts` | `version: 2`；frame、shell、支座、端释放、Equal/Diaphragm/Body、组、荷载 | 必须补齐各对象的物理语义和兼容性校验 |
| `frontend/src/features/fea3d/projectStorage.ts` | 保存 `{model, library}`，使用 localStorage | 只上传 model 会遗漏材料和梁截面 |
| `frontend/src/features/fea3d/analysisDefinitions.ts` | 静力、模态、反应谱、线性模态时程的输入定义 | 后端要建立工况依赖图和能力查询 |
| `frontend/src/app/store/slices/propertiesSlice.ts` | 材料 E/ν/密度，截面 area/Ix/Iy/dimensions | 需要局部轴映射、扭转常数、质量语义 |
| `frontend/src/features/fea/shared/combinations.ts` | Linear Add / Envelope，引用分析工况 | 后端不能把所有组合都当可叠加静力 |
| `frontend/src/pages/Projects.tsx` | Supabase `projects`，以 `user_id` 查询项目 | 已有个人项目入口；未核验远端数据库的表约束和 RLS |
| `frontend/README.md` | 明确当前 FEA 是前处理器，模型未同步到 Supabase | 需要新增保存版本、运行、任务进度和结果页面 |

### 2.2 必须解决的数据问题

- 2D E 为 kN/m²，A 为 m²，I 为 m⁴；3D 坐标为 m、荷载为 kN，但库的 E 为 MPa、截面几何为 mm。3D JSON 顶层 `units: {force:'kN', length:'m'}` 不足以描述材料库的混合单位。
- 3D `Ix/Iy` 是截面平面中的几何属性，不能凭字段名称直接当成梁局部 `Iy/Iz`。需要确认截面几何算法的轴约定并记录转换。
- 3D 截面缺少完整的 Saint-Venant 扭转常数 `J`；一般截面不能用 `Ix + Iy` 代替 J。非对称截面还可能需要 `Iyz`、主轴方向、剪心；第一版可限制为已验证截面，其他明确拒绝。
- 2D 面荷载是面内**体力密度 kN/m³**，不是板面压力；3D shell 荷载是**表面牵引 kN/m²**。转换时前者需要乘厚度积分。
- 前端的 shell 多边形与渲染三角化不是已验证的分析网格；计算前必须建立网格质量与对象映射。
- 2D 内嵌材料参数可能没有密度；不能据材料名称猜测密度。显式非零自重或模态请求在缺失密度时必须报错。
- 老模型通常没有工况。允许保存与检查，但求解前应建立明确工况；不得静默新增自重或启用默认 DEAD 模式。
- 坐标重合不自动等于连接，框架相交也不自动构成节点；分裂、合并、刚接等修改应进入版本变更记录。

## 3. 功能边界与交付阶段

### 3.1 能力矩阵

下表是计划，不是现有支持声明。运行时 `GET /api/v1/capabilities` 必须只发布已安装且通过验收的能力；不能根据“2D/3D”或依赖是否可 import 就宣布全量支持。

| 功能 | 主实现建议 | 阶段 / 约束 |
| --- | --- | --- |
| 2D 桁架、Euler–Bernoulli 平面梁 | 自有 NumPy/SciPy | P1；解析解与自由度测试 |
| 2D CST 三角形、Q4 平面应力/应变 | 自有内核 | P2；patch test、积分、锁死边界 |
| 3D 空间桁架、空间梁 | Pynite adapter 起步；自有内核逐步接入 | P1；截面/局部轴/端释放可验证子集 |
| Timoshenko 梁 | 自有或经验证 adapter | P2/P3；需要剪切面积与剪切锁死验证 |
| 四边形 plate/shell | Pynite 的已验证 formulation 或自有内核 | P2；不把 Shell-Thin/Thick 自动映射为等效能力 |
| 通用多边形 shell | 网格服务 + 已验证单元 | P2/P3；边界、洞口、连接兼容 |
| Equal、XY 刚性楼板、Body | 统一约束编译或 adapter 专用实现 | P2；不支持的组合必须拒绝 |
| 线性静力、多工况、线性组合、包络 | 共享分析与后处理 | P1 |
| 模态 | 自有 K/M + SciPy，或经验证 Pynite 路径 | P3；质量源、模态归一化、参与系数 |
| P-Delta、单向受拉/受压 | 经验证 Pynite / 自有迭代 | P3；每个荷载组合独立求解 |
| 反应谱 SRSS/CQC | 共享动力分析模块 | P3；先验证模态、输入谱和质量覆盖 |
| 线性模态时程 | 共享模态积分模块 | P3；时间步、插值、阻尼与初值明确 |
| 线性屈曲、实体、接触、通用非线性 | FEMaster adapter 或专项内核 | P4 选做；独立验收，不属于 P1 承诺 |
| 参数化建模、检查和结果解读 | AI 工具 + 确定性模型命令 | P2 起逐步开放 |
| 截面尺寸/选型优化 | 优化服务 + 共享计算任务 | P3；先做低维离散选型 |
| 形状优化、拓扑优化、多目标优化 | 专项优化模块 | P4；网格、灵敏度、制造约束成熟后 |
| 规范设计验算 | 独立 design-check 插件 | 分规范/版本单独交付；不能以应力计算替代设计验算 |

### 3.2 首期明确不承诺

首期不承诺通用材料非线性、接触、大变形、任意截面翘曲、任意 shell formulation、自动规范合规、任意规模实时求解。前端仍可保存这些未来功能的输入，但运行前必须获得明确的 unsupported-feature 错误和对象定位。

## 4. 整体架构

采用模块化单体代码库，按进程分离 API、调度、计算和 AI。初期不拆成大量微服务；业务边界通过接口和依赖规则维持。

```mermaid
flowchart LR
    UI[前端 2D / 3D] --> API[FastAPI /api/v1]
    SDK[外部程序 / Python SDK] --> API
    AI[AI Agent / 工具网关] --> API
    API --> AUTH[身份与项目权限]
    API --> APP[模型 / 计划 / 任务 / 结果服务]
    APP --> DB[(PostgreSQL JSONB + 元数据 + 任务)]
    DB --> DIS[调度器与租约管理]
    DIS --> WORK[独立 Worker / 隔离子进程]
    WORK --> DB
    WORK --> PRE[规范化 / 网格 / 自由度 / 约束]
    PRE --> REG[求解器注册表与适配器]
    REG --> PY[自有 Python + NumPy + SciPy]
    REG --> PN[Pynite]
    REG --> FM[FEMaster 可选进程]
    PY --> POST[后处理与数值质量检查]
    PN --> POST
    FM --> POST
    POST --> STORE[(本地文件 / 私有对象存储)]
    POST --> DB
    STORE --> APP
    API --> EVENTS[SSE / 轮询]
    EVENTS --> UI
```

### 4.1 模块责任

| 模块 | 职责 | 禁止承担 |
| --- | --- | --- |
| `api` | HTTP、鉴权上下文、DTO、错误映射、限流 | 刚度组装、长期求解、任意文件访问 |
| `application` | 项目/模型版本/分析计划/任务/结果用例、事务 | 求解器私有对象持久化 |
| `domain` | 单位、结构对象、工况、约束、能力、领域错误 | FastAPI、数据库 ORM、LLM SDK 依赖 |
| `preprocessing` | 老格式导入、规范化、网格、DOF、映射与检查 | 静默修改边界条件、忽略荷载 |
| `solvers` | 单元、稀疏组装、线性代数、分析算法与 adapters | 用户鉴权、HTTP、读取任意数据库表 |
| `postprocessing` | 反力/内力/应力、包络、切片索引、结果质量 | 修改原模型、把失败填成零结果 |
| `workers` | 租约、资源预算、隔离、取消、发布结果 | 自行更换用户要求的分析类型 |
| `optimization` | 设计变量、目标、约束、候选评估与恢复 | 绕过配额、自行放松工程约束 |
| `agents` | 意图、提案、工具调用、证据归纳 | 直接执行 SQL/Python/shell 或伪造数值 |
| `infrastructure` | PostgreSQL、文件/S3、身份、遥测 | 将业务策略隐藏于存储实现 |

依赖方向：API/Worker → Application → Domain；基础设施实现 Application 定义的 ports；自有数值内核仅依赖明确的数学和数据组件。编译后的分析模型可以完全脱离数据库，用于本地 SDK、基准测试和批处理。

## 5. 模型、版本与单位契约

### 5.1 四类数据对象

1. **Source Document**：前端原始 JSON、来源格式、导入 profile、文件散列；保留以便追溯。
2. **Model Revision**：可持久化、完整且不可变的领域模型；包含材料、截面、荷载、工况、质量源、单位和对象 ID。
3. **Analysis Model**：由指定 revision 和 mesh/analysis settings 编译而来；包含分析网格、自由度表、约束方程、数值数组及源对象映射。
4. **Result Set**：特定 revision、analysis plan 和 execution attempt 的结果，附质量状态、引擎/版本/环境、字段定义和 provenance。

前端对象、分析单元、渲染三角形使用不同 ID 空间。不能用求解器数组行号代替业务对象 ID。

### 5.2 模型身份

- `tenant_id`：个人或组织空间；单用户本地也建立默认 tenant。
- `project_id`：项目；一个 tenant 可拥有多个项目。
- `model_id`：项目内独立的 2D、3D 模型或方案。
- `model_revision_id`：不可变版本 UUID；与 UI 内 `node:1` 等局部 ID 区分。
- `branch_id` / `base_revision_id`：主线和优化/AI 方案分支；首期可以只实现 main 与显式候选分支。
- `schema_version`：后端模型 schema 版本，不复用前端 `version: 1/2` 判断维度。
- `content_hash`：SI 规范化模型内容的 SHA-256；运行输入另外包含 mesh、plan、solver 等散列。

ID 对整份 revision 唯一，实体命名空间明确；复制模型可以保留局部对象 ID，但任何外部引用必须附 model/revision 上下文。

散列必须有固定的 canonicalization 规范：键排序、数值序列化、UTF-8、负零处理及 schema/normalizer 版本明确，拒绝 NaN/Infinity；无序实体集合可按 ID 排序，节点连接顺序、曲线采样和时程顺序必须保留。不得通过低精度舍入让不同工程模型意外得到同一 hash。原文件 hash 与规范模型 hash 分开保存；数值容差内等价不代表字节散列相同。

### 5.3 单位和坐标

内部统一使用 **N、m、kg、s、rad、Pa**。在 API 边界执行转换，内核不再猜测单位。结果始终附物理量和单位；前端显示 kN、mm、MPa 时只改变显示。

| 现有来源 | 转 SI | 注意 |
| --- | --- | --- |
| 2D E：kN/m² | × 1000 → Pa | 不能按 MPa 导入 |
| 3D 库 E：MPa | × 10⁶ → Pa | 206000 MPa → 2.06×10¹¹ Pa |
| 3D 截面尺寸 mm、A mm²、I mm⁴ | × 10⁻³、10⁻⁶、10⁻¹² | 不同量纲分别处理 |
| 节点力 kN、力矩 kN·m | × 1000 | 转角以 rad 输出 |
| 框架均布荷载 kN/m | × 1000 → N/m | 明确全局/局部坐标 |
| 2D area 体力 kN/m³ | × 1000 → N/m³ | 按单元体积积分 |
| 3D shell 面牵引 kN/m² | × 1000 → N/m² | 按真实表面积积分；另区分法向压力 |
| 材料密度 kg/m³ | 不变 | 不能当重量密度 N/m³ |
| 动态函数无量纲纵坐标 × scale(m/s²) | 得到加速度 m/s² | 不能又额外乘一次 g |

2D 在 XY 平面工作，默认重力沿 -Y；3D 为 Z-up，默认重力沿 -Z。这是新建模板的显式配置，不应在没有记录的情况下套用于旧模型。允许自定义重力向量，模态质量换算的重力标量与空间重力方向分别记录。

导入器 profile 例如 `frontend-fea2d-v1`、`frontend-fea3d-v2` 固定上述历史语义。对于不属于这些格式的 JSON 必须提供显式单位；缺失或自相矛盾时返回 `UNIT_PROFILE_REQUIRED`。保留原数值、转换规则版本和转换后数值。

梁局部 x 从 I 指向 J；用 reference vector 构建右手局部 y/z，再按明确定义的轴角旋转。接近共线时采用固定备用参考轴并记录；保存最终 transformation 供结果检查。端释放的 UX/UY/UZ/RX/RY/RZ 在旧 3D 文件中是**局部**量，支座是**全局**量，二者不能混用。

### 5.4 一个完整的最小规范模型示例

以下是拟定 `fea-model/1.0` 的最小 2D 悬臂梁示例，不是当前前端可直接导入的格式。模型 schema 使用按 `kind` 区分的联合类型，禁止未知计算字段；扩展数据只能放在不参与求解的 `metadata` 中。

```json
{
  "schema_version": "fea-model/1.0",
  "dimension": 2,
  "units": {"force": "N", "length": "m", "mass": "kg", "time": "s", "angle": "rad"},
  "coordinate_system": {"plane": "XY", "up_axis": "Y", "handedness": "right"},
  "gravity": [0, -9.80665, 0],
  "nodes": [
    {"id": "node:1", "coordinates": [0, 0, 0]},
    {"id": "node:2", "coordinates": [3, 0, 0]}
  ],
  "materials": [
    {"id": "mat:steel", "kind": "isotropic_elastic", "E": 200000000000, "nu": 0.3, "mass_density": 7850}
  ],
  "sections": [
    {"id": "sec:1", "kind": "frame2d", "material_id": "mat:steel", "A": 0.01, "Iz": 0.00000833}
  ],
  "elements": [
    {"id": "frame:1", "kind": "frame2d", "formulation": "euler_bernoulli", "node_ids": ["node:1", "node:2"], "section_id": "sec:1"}
  ],
  "supports": [{"node_id": "node:1", "fixed_dofs": ["UX", "UY", "RZ"]}],
  "constraints": [],
  "load_patterns": [{"id": "pattern:1", "name": "Tip load", "self_weight_multiplier": 0}],
  "loads": [
    {"id": "load:1", "kind": "nodal", "pattern_id": "pattern:1", "target_id": "node:2", "coordinate_system": "global", "force": [0, -1000, 0], "moment": [0, 0, 0]}
  ],
  "load_cases": [
    {"id": "case:1", "kind": "linear_static", "patterns": [{"pattern_id": "pattern:1", "factor": 1}]}
  ],
  "load_combinations": [],
  "mass_sources": [],
  "functions": [],
  "groups": [],
  "metadata": {"name": "3 m cantilever"}
}
```

3D frame section 需要 A、Iy、Iz、J，按 formulation 决定是否还需要 Ay/Az、Iyz 等；各向同性 G 可由 E/ν 推导，若同时给 G 则验证一致性。属性库提供几何到 section properties 的可版本化计算器。只对已实现形状计算 J；自定义截面允许提供有来源的 J，不允许任意补常数。

### 5.5 模型校验分层

| 层 | 检查 | 失败处理 |
| --- | --- | --- |
| 输入 | JSON 大小、深度、数组长度、finite number、schema、未知字段 | 400/413/422，不创建计算任务 |
| 引用 | ID 唯一、材料/截面/模式/工况引用、工况依赖无环 | 返回 JSON Pointer 与对象 ID |
| 几何 | 零长度、重复、共面性、方向、Jacobian、网格退化 | 错误阻断；可修复项给提案 |
| 物理 | 材料范围、单位、DOF、端释放、质量源、荷载量纲 | 不自动补刚度或支座 |
| 能力 | 所需单元/约束/分析/结果均被指定引擎支持 | `UNSUPPORTED_FEATURE` |
| 数值 | 约束秩、刚体模态、奇异矩阵、残差、收敛 | 记录诊断，不伪装成功 |

草稿可包含不完整建模数据；可计算 revision 必须通过结构 schema。缺截面等可保留为诊断但必须阻止计划执行。每份检查记录 `validator_version`、revision hash 和时间，模型变化后旧检查不能当作当前检查。

## 6. 数据库设计与保存协议

### 6.1 核心表

所有业务表均带租户归属；子表通过组合外键保证同一 tenant/project，避免仅依赖应用层拼接过滤条件。

| 表 | 关键字段 / 用途 |
| --- | --- |
| `tenants`、`users`、`memberships` | 组织、用户、身份主体和成员状态 |
| `projects`、`project_memberships` | 项目与角色；保留现有 project ID |
| `models`、`model_branches` | 模型身份、维度、分支 head revision、乐观锁版本 |
| `model_drafts` | 可更新草稿 JSON、编辑者、ETag；不能被任务引用 |
| `model_revisions` | 不可变 `source_json` / `canonical_json` JSONB、schema、hash、base、library snapshot |
| `validation_reports` | revision/validator、issues、可计算状态 |
| `analysis_plans` | revision、请求、解析后的引擎/工况 DAG/settings、plan hash、有效期 |
| `analysis_jobs` | plan/revision、状态、提交主体、优先级、预算、取消标志、幂等键 |
| `job_attempts` | attempt、worker、lease、fencing token、引擎/环境、开始结束/错误 |
| `job_events` | job + 单调 sequence、阶段、进度、可恢复 SSE 事件 |
| `result_sets` | 成功发布的 manifest 引用、summary JSONB、质量状态、attempt |
| `result_artifacts` | 私有 storage key、格式、字节数、校验和、字段与分块元数据 |
| `agent_runs`、`agent_tool_calls` | 意图、授权范围、输入/输出引用、预算、审计信息 |
| `model_proposals` | base revision、结构化命令/diff、预检查、应用状态 |
| `optimization_studies`、`optimization_candidates` | 目标约束、变量、候选 revision、job/result 引用、可行性 |
| `audit_events` | 授权、修改、运行、下载、删除等事件；不记录秘密 |
| `outbox_events`（后期） | 引入外部 broker 时的事务消息和投递去重 |

建议索引：`(tenant_id, project_id, created_at)`、`(model_id, branch_id, revision_no)`、队列的 `(state, resource_class, priority, created_at)` 部分索引、`(job_id, sequence)` 唯一索引、请求幂等唯一索引。JSONB 仅对确有查询需求的字段建索引，不给大型模型全字段建 GIN 索引。

### 6.2 推荐保存路径：前端 → API → 数据库

1. 前端将原模型、完整属性库和 source profile 发送到版本 API；服务器鉴权、检查 payload 并规范化。
2. 同一事务写入不可变 revision、validation report，并用 `If-Match`/ETag 比较更新分支 head。
3. 成功返回 `201`、revision ID、hash、ETag 和诊断。冲突返回 `412 PRECONDITION_FAILED`，保留用户本地编辑，提供差异比较。
4. 前端取得确定 revision ID 后再请求分析计划/任务；Worker 从数据库读取此 revision，校验内容散列后编译。

这仍然满足“前端 JSON 提交到数据库后，后端接到请求去数据库读模型”的流程，同时集中保存校验和租户权限。

### 6.3 如需保留 Supabase 直写

可允许浏览器通过 RLS 写 `model_drafts`，但正式 revision 由受控发布 API/RPC 冻结。求解请求不得接受任意未验证草稿。发布操作必须校验草稿版本、租户、属性库快照并生成 revision；不建议普通客户端直接 UPDATE 正式 revision、job state 或 result。

前端当前 `.eq('user_id', user.id)` 只是客户端过滤，并不能证明服务端安全。上线前必须检查实际 RLS 与数据库角色。[PostgreSQL 行级安全说明](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)、[Supabase RLS 文档](https://supabase.com/docs/guides/database/postgres/row-level-security)。

### 6.4 大模型及版本生命周期

初期规范模型完整 JSONB 存数据库，设置可配置大小上限。大模型将几何/网格数组拆成有散列的私有 artifacts，数据库 JSON 保存 manifest 和完整引用；所有引用都必须冻结，不能指向可被覆盖的文件。保存增量用于编辑便利，但运行使用已经物化的完整快照。

删除采用“逻辑删除 → 等待活动任务结束/取消 → 保留期 → 引用检查 → 清理 artifacts”；运行中 revision 不得被物理删除。备份同时覆盖数据库与存储；定期验证恢复后模型、manifest、文件散列一致。

## 7. API 设计与外部调用

所有公开接口使用 `/api/v1`，HTTPS 部署；本地默认 `127.0.0.1:8000`。API 版本、模型 schema、结果 schema、adapter 版本独立演进。OpenAPI 是机器可读契约，生成 TypeScript/Python 客户端和工具 JSON Schema。

### 7.1 主要端点

| 方法与路径 | 用途 |
| --- | --- |
| `GET /capabilities` | 返回本部署/主体可用引擎、版本、formulations、分析与资源上限 |
| `POST /projects`、`GET /projects` | 项目管理；按权限分页 |
| `POST /projects/{project_id}/models` | 建立独立 2D/3D 模型 |
| `POST /models/{model_id}/revisions` | 导入并冻结版本，要求 base/ETag |
| `GET /models/{model_id}/revisions/{revision_id}` | 查询授权版本与来源 |
| `POST /model-revisions/{revision_id}/validations` | 确定性模型检查 |
| `POST /analysis-plans` | 校验请求，选择引擎、展开依赖、估计资源，返回可复核计划 |
| `GET /analysis-plans/{plan_id}` | 查看冻结计划与能力选择理由 |
| `POST /analysis-jobs` | 从 plan 建立异步任务；`Idempotency-Key` 必填 |
| `GET /analysis-jobs/{job_id}` | 状态、阶段、当前 attempt、时间和结果链接 |
| `GET /analysis-jobs/{job_id}/events` | SSE 事件；支持 Last-Event-ID |
| `POST /analysis-jobs/{job_id}/cancel` | 幂等取消请求 |
| `POST /analysis-jobs/{job_id}/retries` | 明确重跑；创建新 job，关联原 job |
| `GET /results/{result_id}/summary` | 小型摘要、极值、质量与 provenance |
| `GET /results/{result_id}/manifest` | 可用结果字段、位置、维度、单位、artifact 索引 |
| `POST /results/{result_id}/queries` | 按工况、对象、字段、时间/模态选择结果切片 |
| `POST /results/{result_id}/exports` | 大型 CSV/VTK 等异步导出任务 |
| `GET /artifacts/{artifact_id}/download` | 再鉴权后流式下载或发短时签名 URL |
| `POST /model-proposals`、`POST /model-proposals/{id}/apply` | 建模提案及有 base/ETag 的事务应用 |
| `POST /agent-runs`、`GET /agent-runs/{id}` | AI 任务和工具审计摘要 |
| `POST /optimization-studies`、`GET /optimization-studies/{id}` | 优化问题定义与进度 |
| `POST /optimization-studies/{id}/cancel` | 取消优化与其未完成候选任务 |

表中省略共同前缀 `/api/v1`。耗时的校验/网格/查询/导出可返回 `202` 并使用同一任务基础设施；普通模型检查设 CPU/大小上限，不无限阻塞 API。

### 7.2 分析计划示例

```json
{
  "model_revision_id": "rev_opaque_example",
  "analysis": {"kind": "linear_static", "case_ids": ["case:1"], "combination_ids": []},
  "solver": {"mode": "auto", "allowed_engines": ["native", "pynite"]},
  "mesh": {"strategy": "preserve_explicit_elements", "generator_version": "mesh/1"},
  "outputs": {"fields": ["nodal_translation", "nodal_rotation", "support_force", "support_moment", "member_force"], "member_stations": 21},
  "budget": {"wall_time_seconds": 120, "memory_mib": 2048, "max_dofs": 50000}
}
```

示例 ID 是不透明占位标识，实现时使用 UUID。数值预算是请求值，实际值取请求与管理员/租户限额的较严格者；50,000 DOF 不是性能保证。

计划响应包含 resolved engine/version、adapter version、所有规范化 settings、required capabilities、case DAG、警告、资源估计区间、`plan_hash` 和到期时间。若用户指定 `mode: explicit`，必须精确选择所要求的引擎及版本；不可偷偷 fallback。`auto` 的选择也要可解释并冻结。

### 7.3 创建任务与幂等

```http
POST /api/v1/analysis-jobs
Authorization: Bearer <access-token>
Idempotency-Key: <client-generated-uuid>
Content-Type: application/json

{"plan_id":"plan_opaque_example","expected_plan_hash":"sha256:<plan-digest>"}
```

```json
{
  "job_id": "job_opaque_example",
  "state": "queued",
  "model_revision_id": "rev_opaque_example",
  "links": {
    "status": "/api/v1/analysis-jobs/job_opaque_example",
    "events": "/api/v1/analysis-jobs/job_opaque_example/events"
  }
}
```

返回 HTTP `202 Accepted` 和 `Location`。幂等作用域为 `(tenant_id, principal_id, operation, key)`，同时保存请求 hash；相同 key/相同 payload 返回同一 job，相同 key/不同 payload 返回 409。保留时间至少覆盖客户端最长重试窗口，建议任务保留期内保留；不能在客户端重连时重复计费和入队。

内容结果缓存与请求幂等不同：缓存命中仍需鉴权，首期限定同 tenant/project。缓存键包含规范模型、网格、全部分析 settings、精确引擎/adapter/postprocessor 版本、结果 schema 和输出请求；不要只用 model ID。运行时权限被撤销时不得通过缓存重新获取结果。

### 7.4 统一错误

```json
{
  "error": {
    "code": "SECTION_PROPERTY_MISSING",
    "message": "空间梁 frame:7 的截面缺少扭转常数 J。",
    "stage": "validation",
    "retryable": false,
    "issues": [{"entity_id": "frame:7", "path": "/sections/2/J", "severity": "error"}],
    "trace_id": "trace_opaque_example"
  }
}
```

400 语法错误；401 未登录；403 无操作权限；跨租户不可见资源统一 404；409 状态/幂等冲突；412 并发版本冲突；413 超大小；422 物理/能力错误；429 超配额且提供 Retry-After；503 无适配 Worker。异步求解失败写 job 的 error，查询 job 本身通常仍返回 200。

### 7.5 Python SDK / 外部 Agent

SDK 提供 `save_revision`、`validate`、`create_plan`、`submit`、`wait`、`query_results`、`download_artifact`、`cancel`，保持与 REST 同一语义；等待采用退避和超时。服务账号具项目级 scope，可撤销，有到期时间。批量参数扫描使用 batch/study API 与统一配额，不鼓励客户端无限循环提交任务。

独立离线 Python 使用方式可提供 `solve(canonical_model, analysis_settings)`，复用数值域和 adapters；但不具备云平台用户/审计语义，不允许被服务端当成绕过权限的接口。

## 8. 持久任务系统与可靠性

### 8.1 状态机

持久状态建议保持简洁；网格、组装等作为 `phase`，避免不同求解器造成大量不兼容状态。

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: 原子认领 + 创建 attempt
    queued --> cancelled: 尚未开始即取消
    running --> succeeded: 结果原子发布
    running --> failed: 不可恢复错误
    running --> cancel_requested: 请求取消
    cancel_requested --> cancelled: 子进程停止并确认
    running --> retry_wait: 租约过期或可恢复基础设施故障
    retry_wait --> queued: 有限退避重试
    retry_wait --> failed: 超过预算或重试次数
    retry_wait --> cancelled: 用户取消
    cancel_requested --> succeeded: 完成先于取消生效
```

`phase` 依次可为 `loading → validating → meshing → assembling → solving → postprocessing → publishing`。没有可靠进度的直接稀疏分解返回 `progress: null` 和阶段，不伪造百分比。成功附 `quality_status: passed | warning`；非收敛或硬性数值质量失败不能标 succeeded。

### 8.2 PostgreSQL 队列优先

首期在一个数据库事务中写 `analysis_jobs` 与初始事件，因此无需在数据库和 broker 之间做双写。Worker 用短事务中的 `FOR UPDATE SKIP LOCKED` 选任务，原子更新 lease 并创建 attempt；结束事务后才读模型和计算，不能持锁求解。

建议初始 heartbeat 10 秒、lease 60 秒、最多 2 次自动重试，具体按部署调整。任务使用服务器时间，监护进程刷新 heartbeat；数值子进程卡住不应阻止监护进程响应取消。认领时检查资源类别、租户公平性、项目状态和主体权限。

扩展到外部 broker 时，数据库与 outbox 同事务提交，dispatcher 投递 job ID；消费者按数据库状态/lease 去重。消息队列是唤醒与分发机制，数据库才是任务真相来源。

### 8.3 至少一次执行与一次可见发布

不承诺“绝对只执行一次”。网络分区、Worker 崩溃可能导致重复 attempt；用递增 `fencing_token` 防止旧 Worker 发布覆盖新 attempt。

发布过程：

1. 写 `tenant/project/job/attempt/` 下的新 artifact，计算 checksum；存储 key 不可覆盖。
2. 校验所有必需文件存在且完整，生成 manifest；对象存储不依赖跨对象 rename 原子性。
3. 数据库事务比较 job 的 active attempt/fencing token 和状态；插入唯一 result_set、manifest 引用、终态与事件。
4. 事务成功才对外暴露结果。文件写完但数据库失败的 attempt 产生孤儿文件，由延迟 GC 清理。

任务状态使用 compare-and-set 控制竞态。取消和成功竞争时，以最终发布事务决定；API 必须允许“取消请求收到但任务已经成功”的结果，不把已发布结果改成 cancelled。

### 8.4 故障分类和资源限制

- 临时网络/Worker 丢失：有限自动重试，同 revision、plan、引擎版本，不换物理分析。
- 模型错误、奇异矩阵、不支持功能、不收敛：不盲目重试；返回定位和建议，修改后新建版本/计划。
- OOM/超时：终止进程树，记录资源峰值；不自动提升预算。预算有余额且策略明确时才允许有限基础设施重试。
- 崩溃恢复：扫描过期 lease、未发布 artifact 和异常终态；旧 attempt 可保留诊断但不能提供正式结果。
- 进程池与 BLAS/OpenMP 线程共同限额，避免 N 个任务各启动 N 条计算线程。内存分解 fill-in 可能远大于原稀疏矩阵，DOF 计数只能做粗略估计。
- 取消先请求协作停止，超过 grace period 后终止整个进程树；Windows 使用 Job Object 等等效机制，Linux 使用进程组/cgroup。
- 所有迭代、时间步、工况数、模态数、结果采样、输出大小和优化候选数必须有限额。

### 8.5 通知机制

SSE 传阶段、状态、警告和 result ID，绝不传完整数组。事件先持久化再广播，sequence 用于重连；断线后补读，超过保留窗口时重新读取 job 状态。每次连接和重连鉴权，长连接定期检查令牌/成员状态。

浏览器原生 EventSource 不能随意设置 Authorization header：可使用 fetch streaming + Bearer，或同站 HttpOnly cookie；不得把长期 JWT 放在 URL。代理需要关闭 SSE 缓冲并设置心跳；不支持 SSE 时退避轮询。外部 webhook 可后续加入，需签名、去重、重试和目标地址限制。

## 9. 数值内核与求解器适配

### 9.1 借鉴上游的范围

Pynite 的 `FEModel3D` 提供面向节点、构件、材料和工况的建模入口，以及不同分析方法。适合借鉴对象到分析的组织方式，并接入经过验证的框架静力/二阶子集；它不提供本项目需要的多租户、任务调度、不可变版本和统一结果协议。[Pynite 官方仓库](https://github.com/JWock82/Pynite)、[FEModel3D 文档](https://pynite.readthedocs.io/en/stable/FEModel3D.html)。

Pynite 区分线性分析与单向构件迭代、P-Delta；本项目 adapter 必须保留这种区别，不能把所有请求送入 `analyze_linear()`。[Pynite 分析文档](https://pynite.readthedocs.io/en/latest/analysis.html)。

FEMaster 核心为 C++，公开说明包含梁/壳/实体、静力、特征值及其他分析能力，适合作为可选引擎与架构参考。它的 input-deck/CLI 边界可封装为 Python adapter；是否接入特定单元、约束和输出格式需要逐项验证，不能将上游功能列表直接复制成本平台支持列表。[FEMaster 官方仓库](https://github.com/Luecx/FEMaster)、[官方 Wiki](https://github.com/Luecx/FEMaster/wiki)。

**下述模块设计是针对本项目的建议，不是对两个上游内部源码逐行审计后的描述。** 上游 latest/main 会变化，实施时固定 tag/commit、wheel/binary hash、adapter 版本和许可证清单。

### 9.2 Adapter 协议

```python
class SolverAdapter(Protocol):
    def capabilities(self) -> SolverCapabilities: ...
    def validate(self, model: AnalysisModel, plan: AnalysisPlan) -> list[Issue]: ...
    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedModel: ...
    def solve(self, prepared: PreparedModel, context: SolveContext) -> RawResult: ...
    def normalize_results(self, raw: RawResult, mapping: EntityMap) -> ResultBundle: ...
```

这只是接口草案。`SolveContext` 提供取消令牌、阶段事件、资源限额、工作目录、seed 和日志通道。求解器不持有数据库凭据；Worker 读取模型并将纯数据交给它。原始库对象生命周期仅在当前 attempt 进程中。

能力描述至少包括：支持的维度、element formulation、材料模型、约束、荷载类型、分析算法、质量矩阵、所需参数、结果字段和已知限制。必须支持组合能力判断，例如“该引擎支持梁和壳”不等于“该引擎支持带此种 MPC 的梁壳混合二阶分析”。

### 9.3 选择策略

1. 从模型与请求收集必需能力，包括输出字段、DOF、连接、质量和非线性假设。
2. 构造 required capabilities，与部署可用引擎和版本取交集。
3. 用户 explicit 选择必须命中；auto 按项目策略、验证等级、资源估计和可用性排序。
4. 返回排除理由、选择理由和执行计划，执行时复查引擎仍可用；不可用时等待/失败，不静默换引擎。
5. 一个耦合结构必须由兼容的统一系统求解；不能把梁交给 A、壳交给 B 后拼接位移。跨引擎只用于独立任务或比较。

### 9.4 自有 Python 内核

流程：单位规范化 → 几何/网格 → 有效 DOF → 单元局部矩阵与荷载 → 坐标变换 → 稀疏组装 → 边界/MPC → 求解 → 恢复 DOF → 内力/应力/反力 → 质量检查。

- NumPy 处理单元小矩阵与向量，内部 float64；SciPy COO 批量组装并合并重复项，转 CSR/CSC 计算；禁止默认构造大规模 dense K。
- 线性静力 `K_ff u_f = f_f - K_fc u_c`；保留原系统恢复反力。非零支座位移必须进入右端项，不能只把受约束 DOF 置零。
- 稀疏直接求解是首期基线；同一 K/约束/材料/状态的多右端项可复用分解。使用 CG 前必须证明目标系统适合 SPD；含 Lagrange multiplier 的系统不能按 SPD 处理。
- 模态求解 `K φ = ω² M φ`，约束消元与质量矩阵一致；处理无质量 DOF、刚体模态、近重根，报告频率、归一化、参与系数和有效模态质量。
- 不用显式矩阵求逆代替 solve。线性代数后端能力可参考 [SciPy sparse.linalg](https://docs.scipy.org/doc/scipy/reference/sparse.linalg.html)。

### 9.5 DOF、连接、端释放与 MPC

2D frame 激活 UX/UY/RZ；2D continuum 只激活 UX/UY；3D frame 常用六 DOF，solid 通常三平移，shell 按 formulation 定义。共享节点的有效 DOF 为连接单元的并集；纯 continuum 节点不应凭空增加零刚度转动自由度。

孤立节点、无刚度 DOF 和实际机构必须区别诊断。不能以“删除所有奇异 DOF”修好模型。膜与梁共节点仅共享膜支持的运动学，不能默认为传递弯矩的刚接；需要明确连接模型。

端释放在构件局部坐标下执行，使用静力凝聚时同步处理刚度与等效荷载、恢复端力；不能只清零一行一列或只把结果端力置零。重复释放造成内部机构时明确失败。

线性 MPC 优先表示为 `u = T q + u0`，系统化为 `Tᵀ K T` 与相应右端项；质量矩阵同样变换。检测重复/冲突/冗余约束与支座冲突，保存恢复约束力所需信息。若 adapter 内部直接处理 MPC，则不得在外部再约束一次。

XY 刚性楼板满足平面刚体运动，例如 `u_x = u_rx - θ_z(y-y_r)`、`u_y = u_ry + θ_z(x-x_r)`，不是简单把所有 UX/UY 相等。Body 应使用包含偏心距离的 3D 刚体关系；参考点、保留 DOF、容差和物理假设都要写入计划。

### 9.6 网格和对象映射

- 2D 当前三/四节点 area 可作为显式单元输入；需要方向、Jacobian 和扭曲检查，不因前端画得出来就视为可计算。
- 3D shell 边界先生成分析网格；保持相邻面和边界梁节点兼容，记录分裂规则。首期不具备通用 mesher 时，只接收经过校验的明确单元拓扑。
- 区分面几何、渲染网格和 FE 网格；FE 节点/单元 ID 必须可反查源 face/frame。
- 网格参数包含尺寸、曲率/质量条件、合并容差、生成器版本和 seed，进入缓存键。
- 梁内节点和截面/荷载不连续位置必须纳入分段；跨中均布荷载等效成节点力的算法应保持平衡与弯矩。
- 云图值需标明积分点、单元端、节点外推或平滑结果；跨材料、截面和不连续边界不得默认平均。

### 9.7 自重、质量源与动力分析

自重是重力荷载：质量密度 × 重力向量 × 体积；质量矩阵是惯性属性，二者分开计算。质量源必须记录来源对象/模式、权重、转换规则与去重策略。若同时 element self mass 和包含相同自重的 load-derived mass，报告重复贡献；不能仅相加。

负向重力荷载转换质量时需显式说明投影与符号约定；不能对所有力取绝对值再除 g，侧向风力不应自动成为质量。支持一致/集中质量需写入 formulation 和 plan。

反应谱与模态时程依赖同 revision/mesh/mass/constraints 的模态 case；用有向无环图调度并缓存。谱输入定义周期 s、加速度类型/量纲、阻尼、插值和外推政策。CQC/SRSS 输出通常是统计峰值，不能当作同一时刻的有符号静力向量；模态有效质量不足时必须有质量警告或按设定阻断。

时程保存初始条件、输入步长、输出步长、插值、积分方法和阻尼。区分模态叠加时程与直接积分，验证截断模态误差；禁止用用户的“steps”无限生成结果。

### 9.8 组合与数值质量

静力线性组合只对同一线性系统、相容结果种类作叠加；非线性组合必须重新加载求解。包络逐位置/分量保存 min/max、控制工况与时间/站点，不把不同分量的极值当成一个同时发生的力状态。时程组合必须时间轴一致；谱峰值与静力的组合由明确规则处理，不能直接 Linear Add。

质量检查包括：线性方程残差、整体力/力矩平衡、约束满足、变换一致性、能量/刚度对称性（适用时）、迭代收敛、网格质量和特征值诊断。力与力矩不能直接混合做无量纲残差；需按 DOF 类别及参考力/长度分别归一化。

极小残差不能证明模型正确或无机构，奇异性/稳定性诊断必须独立存在。不收敛的最后迭代可以作为标记为 diagnostic 的 artifact 保存，不能作为合格设计结果使用。

## 10. 结果返回前端：推荐协议

### 10.1 为什么分层

任务完成后不要把整个求解器对象或所有时间步 JSON 一次返回。数值数组规模随节点、单元、工况和时间步相乘；会消耗数据库 I/O、网络、API 序列化和浏览器内存。

推荐四层：

| 层 | 存储 | 内容 / 使用场景 |
| --- | --- | --- |
| Summary | PostgreSQL JSONB | 状态、最大位移、反力、控制构件、质量与警告，通常几十 KB |
| Manifest | 私有存储 + 数据库索引 | 字段、单位、坐标、关联位置、shape、chunk、来源和散列 |
| 数值结果 | 本地文件 / 对象存储 | float64 原始结果、采样曲线、模态、时程、应力 |
| 可视化派生数据 | 缓存或 artifacts | float32 顶点/位移、索引、颜色场、分级细节；不作为验算原值 |

第一版可使用分工况 `.npy/.npz` 数值文件与受控 JSON 查询；仅由服务器生成并禁止 pickle/object arrays。NPZ 不适合浏览器随机读取和大型切片，不能拿整包解压作为最终大模型方案。第二阶段按使用模式选择 Arrow IPC（浏览器/表格传输）、Parquet（表格归档）、Zarr（多维分块时程）。不要求首版同时实现全部格式。

### 10.2 统一结果语义

每个字段定义 `name`、`components`、`unit`、`coordinate_system`、`association`、`entity_map`、`axes`、`dtype`、`availability`。节点位移的 m 与 rad、反力的 N 与 N·m 分开字段，不在一个数组 metadata 上只写一个单位。

- 梁：站点 `s` 为 I→J 的物理距离，另可提供无量纲 s/L；局部 `[N,Vy,Vz,T,My,Mz]`，分量各有单位和正号定义。截面端力与节点内力区分。
- 2D continuum：σxx/σyy/τxy，明确 plane stress/strain；平面应变的 σzz 按本构恢复，不能按零处理。
- Shell：膜力 N/m、弯矩 N·m/m、横向剪力 N/m 与材料点应力 Pa 分开；top/bottom、局部轴与法向必须明确。
- Solid：积分点六应力分量、应变、可选节点外推；von Mises 仅为指定应力张量的派生量，不是通用规范承载力。
- 模态：归一化和质量参与信息必须随模态振型一起返回；振型幅值不表示真实加载位移。
- 缺少/无效字段用 availability/mask/diagnostic 表示，不能填零。JSON 不传 NaN/Infinity；二进制非有限值按质量策略处理。

### 10.3 Manifest 示例

下面只展示一个节点平移场；完整 manifest 还包含 rotation/reaction/element fields 和每个 artifact 的完整校验信息。占位 hash 应由实际字节计算。

```json
{
  "schema_version": "fea-results/1.0",
  "result_id": "result_opaque_example",
  "model_revision_id": "rev_opaque_example",
  "analysis_plan_hash": "sha256:<plan-digest>",
  "quality": {"status": "passed", "validation_report_id": "validation_opaque_example"},
  "entity_maps": {"nodes": "artifact_node_map", "elements": "artifact_element_map"},
  "fields": [
    {
      "name": "nodal_translation",
      "association": "node",
      "components": ["UX", "UY", "UZ"],
      "unit": "m",
      "coordinate_system": "global",
      "axes": ["case", "node", "component"],
      "shape": [1, 2, 3],
      "case_ids": ["case:1"],
      "dtype": "float64",
      "entity_map": "artifact_node_map",
      "availability_mask": "artifact_translation_mask",
      "artifacts": [{"id": "artifact_displacements", "format": "npy", "sha256": "<file-digest>"}]
    }
  ],
  "provenance": {
    "engine": "native",
    "engine_version": "<pinned-version>",
    "adapter_version": "<adapter-version>",
    "normalizer_version": "<normalizer-version>",
    "environment_digest": "sha256:<environment-digest>"
  }
}
```

2D 未激活的 UZ 在统一显示数组中必须由 mask 标明“非模型 DOF”；如果渲染约定置零，不能把它报告为求解得到的三维位移。

### 10.4 查询与浏览器消费

```json
{
  "field": "member_force",
  "case_id": "case:1",
  "entity_ids": ["frame:1"],
  "components": ["Mz"],
  "stations": {"kind": "uniform", "count": 21},
  "format": "json"
}
```

小查询返回 JSON（值、单位、位置、符号和 provenance）；大查询返回 Arrow/binary 或异步 query artifact。限制 entity 数、站点数、时间跨度、响应字节数；分页/分块 cursor 绑定不可变 result ID。结果查询不是任意 SQL 或表达式执行器。

前端流程：

1. 保存版本 → 获取分析计划与诊断 → 提交任务，立即显示 job ID。
2. SSE 更新阶段；刷新页面后通过项目任务列表恢复状态，不依赖原浏览器请求仍存活。
3. 成功后加载 summary/manifest 与**该 revision**的几何映射，展示质量与工况选择。
4. 用户选位移、内力、应力、模态时才加载相应字段；后台缓存按 result/field/case/slice 分键。
5. 大数组在 Web Worker 解码，可视化转 float32；高精度读数从原始 float64 数据查询。变形放大倍数只影响绘图，不改数值。
6. 模型已被继续编辑时明确显示“结果属于版本 N”；不得把旧结果套到新的节点顺序上。支持打开分析版本或明确比较版本。

后端可提供用于静力平衡的汇总；谱组合峰值反力不应显示为可直接平衡的同一时刻总反力。

### 10.5 安全、缓存与保留

存储 bucket 私有；artifact ID 先经项目鉴权再解析 storage key。签名 URL 短时有效，例如 60–300 秒可配置，日志不记录完整 URL；浏览器不能拼接任意租户路径。签名 URL 在到期前通常仍可使用，若要求成员撤销后立即失效，应走鉴权代理下载而非长期直链。

manifest 不存过期 URL，只存 artifact ID 与稳定元数据。设置明确 CORS、Content-Type、Content-Disposition、ETag/checksum；共享 CDN 缓存必须隔离身份/项目，不能因同 URL 泄露私人结果。大型下载使用流式或 Range，不能把整个文件读进 API 内存。

原始结果、可再生可视化缓存、日志、模型版本采用不同保留期。清理先检查引用与项目策略；优化淘汰候选可以保留摘要/hash，重算需要的模型和参数应依然可追溯。

## 11. 多用户、多项目与运行安全

### 11.1 权限模型

建议角色：owner/admin 管成员与配额；editor 修改模型；analyst 创建分析与结果查询；viewer 只读；agent-service 使用细粒度 scope。用户可以组合角色，后端最终检查具体动作，不依赖前端按钮隐藏。

权限动作至少包含 `model:read/write`、`analysis:submit/cancel`、`results:read/export`、`optimization:run`、`proposal:apply`、`project:manage`。主体与 tenant 来自经验证身份和成员记录，不能信任请求 JSON 的 user_id/tenant_id。

使用 Supabase/OIDC 时验证 JWT 签名、issuer、audience、expiry 与密钥轮换；服务端管理员 key 仅限可信服务。生产数据库应用角色不应是 owner/superuser/BYPASSRLS；连接池中的 tenant 上下文使用事务级设置并在事务结束清除。[PostgreSQL RLS 的角色例外说明](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)。

队列、事件、缓存、临时目录、对象存储、优化候选及 AI 记忆全部带租户作用域。Worker 在启动任务前重新检查权限和项目状态；项目删除/成员撤销触发取消策略，结果访问始终检查当前权限。

### 11.2 隔离与预算

Python Worker 使用每 job 独立目录和受限子进程；仅可信 adapter/plugin 可在服务端安装。FEMaster 调用使用固定允许的 executable、参数数组和受控输入文件，拒绝用户路径/命令注入，限制 include 引用与文件大小。输入 JSON 和上传 mesh 不得触发反序列化任意对象。

每租户设置并发数、排队数、CPU 时间、内存、存储、单模型 DOF/单元数、AI token/调用数、优化总评估次数与费用预算。调度采用租户公平队列，交互小任务与批量优化分资源类别，防止一个优化 study 耗尽所有 Worker。

TLS、精确 CORS、Cookie 场景的 CSRF、秘密管理、依赖锁定和审计是部署要求。模型名称、PDF 文字、材料描述和上游文件都是不可信数据，不可成为 Agent 的系统指令。

## 12. 云部署与本地部署

### 12.1 共同运行接口

通过 `DatabaseRepository`、`ArtifactStore`、`IdentityProvider`、`JobDispatcher`、`SolverRegistry` 接口替换基础设施。核心分析结果与模型契约一致；不同部署 profile 只决定身份提供方、存储和调度资源。

| Profile | 数据库 / 队列 | 存储 | 身份 | 使用场景 |
| --- | --- | --- | --- | --- |
| `local` | 本机 PostgreSQL，DB queue | 本机数据目录 | 自动创建的本地主体 + 安全随机 token | 单用户离线，默认 loopback |
| `local-team` | 本机/局域网 PostgreSQL，DB queue | 文件服务或 S3 兼容服务 | 本地账户或组织 OIDC | 多用户本地服务器，TLS |
| `cloud` | 托管 PostgreSQL/Supabase，DB queue 起步 | 私有对象存储 | Supabase/OIDC | 多租户与横向 Worker 扩展 |

选择 PostgreSQL 作为首期三种模式的共同依赖，降低 SQL/RLS/队列差异。SQLite 可以后续作为单用户轻量模式研究，但不是首期支持，不能声称其具备 PostgreSQL 相同的并发、锁和 RLS 行为。

### 12.2 本地不依赖 Docker 的目标安装流程

本地安装 Python、锁定依赖、PostgreSQL，初始化数据库和本地身份，再启动 API、调度器和 Worker。Docker Compose 是便利选项，不是必需项。Windows 计算子进程采用可用的 spawn 方案，所有启动入口受 `if __name__ == '__main__'` 保护；用实际 Windows CI 验证，不能仅依据 Linux 能运行判断本地支持。

M17 已提供以下 CLI；实际安装与权限边界见 [运行手册](docs/runtime.md)。PostgreSQL 由操作员独立安装，`init` 只初始化显式指定的新空 loopback 数据库与新私密目录。

```text
fea doctor                        默认离线；--check-services 检查实际服务
fea init --directory NEW_DIR --solver native-2d
fea serve --env-file NEW_DIR/.env       API 默认绑定 127.0.0.1:8000
fea worker --env-file NEW_DIR/.env      独立求解 Worker 与监护
fea scheduler --env-file NEW_DIR/.env   既有任务租约回收
```

`local` profile 禁止默认绑定 0.0.0.0；loopback 也需要随机会话凭据和严格 origin。若对局域网开放必须切换 team profile，启用正式身份与 TLS。

M16 已增加 frontend 的 API/auth/project provider 配置层，local profile 无 Supabase 配置和外网也可启动并完成已验闭环；cloud provider 按需配置。真实云账号和数据迁移尚未验收，见 [客户端说明](docs/clients.md)。

本地默认无需 AI 网络服务即可保存、求解、看结果；AI 是可选能力，可接用户批准的外部模型或本地模型。云端/本地同步另行设计，不能让两套数据库双向覆盖同一 revision；使用导出/导入包或有冲突检测的显式同步。

### 12.3 云端

前端可以继续 Vercel，API 和 CPU/内存密集 Worker 部署到独立服务。不要将长时间 FEA 塞进前端 serverless handler。API 横向扩展、Worker 按资源队列扩展；调度器需 leader lease 或无冲突的多实例实现。

小规模先用容器/VM + 托管数据库；确有弹性隔离需求后再采用 Kubernetes Job。API 自动扩缩容与 Worker 按排队年龄/预计资源扩缩容分开。数据库连接池和 Worker 并发同时限流，避免扩容把数据库打满。

FastAPI 自身的轻量 BackgroundTasks 不作为持久 FEA 执行系统；独立工作进程的需求也符合其官方对重计算场景的提示。[FastAPI Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)。

### 12.4 依赖与配置

核心：Python、NumPy、SciPy、FastAPI、Pydantic、SQLAlchemy、Alembic、PostgreSQL 驱动、HTTP 客户端；Pynite 作为 optional extra，FEMaster 二进制按平台选装。网格、Arrow/Parquet/Zarr、优化算法库、AI provider 分组安装，避免最小本地安装牵入所有图形和 GPU 依赖。

锁定 Python minor 和各依赖精确版本，并建立 Windows/Linux CI；版本选择以兼容性验证为依据，不在本文假设某个 latest 已兼容。留存 lockfile、容器 digest、BLAS 供应者/线程数、OS/CPU 信息，数值可复现按容差判定，不要求跨平台逐位一致。

配置应包含 `RUN_PROFILE`、`DATABASE_URL`、`ARTIFACT_STORE`、`DATA_DIR`、`AUTH_PROVIDER`、`ALLOWED_ORIGINS`、`ENABLED_SOLVERS`、Worker/BLAS 限额与任务预算。真实凭据不进仓库，前端 `VITE_*` 不能存服务密钥。

## 13. AI Agent、智能建模和自动优化

### 13.1 运行时 Agent 的定位

Agent 读取用户指令和有限模型上下文，生成结构化意图、模型修改提案或分析请求，通过平台 API 执行。权限、物理校验、求解器选择、任务队列和预算由服务端负责。完整工作流与工具契约见 [Agent.md](Agent.md)。

建议先实现三类高价值功能：

1. **建模助手**：由尺寸、跨数、层高、结构体系和库定义创建参数化框架；输出节点/构件/荷载 diff 和假设。
2. **分析助手**：检查模型、解释不支持或不稳定原因、建立分析计划、提交并跟踪任务；不以自然语言“估算值”冒充求解结果。
3. **结果助手**：从 result query 获取控制工况、对象和数值，解释位移/内力趋势，链接具体 revision 和 result。

外部 AI 通过 REST/OpenAPI/SDK；可追加 MCP adapter，但 MCP 只包装同一应用服务和授权逻辑，不另造一条更高权限的后门。

### 13.2 智能建模

采用类型化命令，例如 AddNode、AddFrame、AssignSection、SetSupport、CreateLoadCase；服务器原子应用并再次校验。先 dry-run 生成 proposed revision 与差异，然后按项目授权策略应用到新版本。修改冲突不能让 Agent 覆盖其他人的最新编辑。

PDF/图纸到结构模型分成“识别证据 → 几何校准 → 结构对象候选 → 连接/属性确认 → 分析模型”。保存页码、区域、比例尺、坐标变换、置信度和证据引用。相交线不能直接假定刚接，图纸中的线宽不能直接决定截面，无法识别的支座/材料/荷载应作为缺项。

可先提供规则型检查：楼层节点对齐、构件重复、悬空节点、缺截面、荷载/自重重复、约束冲突、单位异常。建议修复只作为提案，未经项目授权不改变结构受力体系。

### 13.3 优化问题

定义 `OptimizationStudy`，冻结 baseline revision、分析组合、设计变量、目标函数、约束、设计验算插件、算法、seed 和预算。每个候选都是可追溯 revision + analysis job，不能直接覆盖主模型。

目标可选质量、成本、碳排或柔度，多目标用 Pareto 集或显式权重；成本/碳数据必须有来源、地区和版本，不能由 LLM 自行编造。

变量包括：离散截面目录、连续宽高/厚度、有限节点坐标；约束包括位移、层间位移角、应力/设计利用率、频率、稳定性、构造与制造边界。按相同工况体系评估，不能通过删荷载、改支座或降低安全目标获得“最优”。

先做小规模离散截面搜索；连续可微问题可评估 SciPy `minimize` 的约束方法，非光滑/离散问题采用显式离散搜索或合适算法。算法适用性需要基准和评估预算验证。[SciPy optimize](https://docs.scipy.org/doc/scipy/reference/optimize.html)。

### 13.4 优化执行与结果

- baseline 完整计算并验证可行性定义；不可行 baseline 可进入寻找可行解流程，但不能把失败当零目标。
- 生成候选 → 参数合法性检查 → 冻结 revision → 复用分析 API → 质量检查 → 目标/约束计算 → 保存候选。
- 同结构 hash 去重；可复用的数值分解需要证明刚度/约束/状态不变，不能仅凭拓扑相同复用。
- 使用总 wall-time、累计 CPU、候选数、并行数、LLM 调用和费用预算；取消/暂停/恢复保留优化器状态及 RNG 状态。
- 失败候选记 failed/infeasible/unknown 及原因；不把 NaN 变成零质量或零应力。
- 最优候选使用原始高精度求解完整复核全部工况与约束，重新计算自重和质量；代理模型只用于筛选，不能作为最终工程结果。
- 输出基线对比、候选排行榜/Pareto、控制约束、可行性裕度、求解次数、预算消耗及终止原因。
- 用户接受候选时以新版本合并到目标分支，并检查主分支是否改变；自动应用仅限事先明确授权的变量和范围。

拓扑优化作为 P4 专题：要求设计域、非设计域、载荷/支座保护、密度过滤、最小长度尺度、网格依赖验证和制造约束；SIMP 等密度结果还要重建几何并重新网格/分析。不能将一张密度云图直接转换为可建造结构。

## 14. 可观测性、数值验证与测试

### 14.1 可观测性

统一 trace 从 HTTP → plan → job → attempt → solver → artifact → result。日志包含 trace/job/attempt、阶段、数值诊断和有限对象 ID，不记录 token、完整模型、签名 URL 或跨租户上下文。

指标包括排队年龄、各阶段耗时、成功/奇异/非收敛/OOM 比例、RSS 峰值、CPU 时间、artifact 大小、SSE 重连率、按引擎/版本的误差基准。数值日志和平台日志分开保留；用户错误信息中文/英文可本地化，错误 code 保持稳定。

### 14.2 关键测试矩阵

| 类别 | 必须验证 |
| --- | --- |
| 解析解 | 轴杆 PL/EA；悬臂梁 PL³/3EI；简支梁均布荷载；空间轴向/扭转 |
| 单元 | 刚体运动零应变、刚度对称、patch test、Jacobian、材料/厚度缩放 |
| DOF/约束 | 混合节点有效 DOF、非零支座位移、端释放、楼板偏心、重复/冲突 MPC |
| 荷载 | 局部/全局变换、等效节点荷载、自重、2D 体力与 3D 面牵引量纲 |
| 模态/动力 | 单/多自由度解析频率、质量归一化、参与系数、时程与谱基准 |
| 后处理 | 反力平衡、内力符号、包络控制工况、应力位置和跨边界不平滑 |
| 交叉验证 | 自有与 Pynite/FEMaster 的共同能力子集；差异分析而非盲目相等 |
| API/权限 | 跨租户 ID、服务账号 scope、过期令牌、并发保存、缓存/文件越权 |
| 任务可靠性 | 重复提交/投递、Worker crash、lease 过期、旧 attempt 发布、取消竞争 |
| 存储 | 部分文件写入、数据库提交失败、孤儿 GC、恢复备份与 checksum |
| 云/本地 | Windows/Linux 相同输入容差内一致，断网本地基本功能可用 |
| AI/优化 | 工具权限、注入、预算停止、证据引用、不可行解、最终候选复核 |

容差按物理量、单元误差和条件数制定；简单解析题可设较严格相对/绝对容差，网格近似题用收敛趋势，不能全项目统一 `1e-6`。增加网格细化基准以区分离散误差与实现错误。

### 14.3 性能目标

首期给出可测目标而不预先承诺规模：保存与入队 p95 目标可设为 1–2 秒内（不含上传/重网格），任务事件延迟目标数秒内；实际 SLA 由硬件、模型集和负载试验决定。基准记录 DOF、nnz、分解峰值内存、工况数、输出量、CPU/BLAS、并发和完成耗时。

不能将“10 万节点”作为统一容量，因为单元、约束、矩阵结构、工况和时间步对资源影响很大。资源估计服务应逐步用历史样本校正并报告不确定区间。

## 15. 建议目录结构

以下为后续实现目标，当前只有文档；不要据此假定这些文件存在。

```text
backend/
  Agent.md
  Architecture.md
  README.md
  pyproject.toml
  uv.lock
  .env.example
  src/fea_backend/
    api/                 # routes, schemas, auth dependencies, error mapping
    application/         # use cases, transactions, ports
    domain/              # canonical model, units, cases, constraints, errors
    preprocessing/       # importers, normalizer, mesh, dof, validation
    solvers/
      base.py            # adapter protocol + capabilities
      native/            # elements, assembly, linear, modal, nonlinear
      pynite_adapter/
      femaster_adapter/
    postprocessing/      # force/stress recovery, envelopes, result schema
    workers/             # claim, lease, monitor, process runner, publication
    optimization/        # study, variables, objectives, constraints, algorithms
    agents/              # planner, policy, typed tools, evidence, model proposals
    infrastructure/      # db, identity, artifact stores, telemetry
    cli.py
  migrations/
  contracts/             # generated OpenAPI/JSON Schema and compatibility notes
  tests/
    unit/
    numerical/           # analytic cases, patch tests, mesh convergence
    adapters/
    integration/         # real PostgreSQL and artifacts
    contracts/
    security/
    reliability/
    benchmarks/
  examples/              # small canonical models and expected results
  deploy/                # local/cloud configuration and optional containers
```

推荐共享 Pydantic/JSON Schema 生成前端类型；前端显示模型与后端计算模型仍需明确 mapper，不能只把 TypeScript 类型复制成 Python 就视为完成接口契约。

## 16. 实施路线与验收门槛

| 阶段 | 实施重点 | 退出条件 |
| --- | --- | --- |
| P0：盘点与契约 | 接入个人已有代码；单位/轴/截面语义；canonical model；importer；架构决策 | 真实 2D/3D fixture 无信息丢失；缺参数有定位；明确首批引擎能力 |
| P1：可运行闭环 | 身份/项目、JSONB revision、DB queue、2D 梁与 3D 梁子集、summary/切片、前端任务结果、本地模式 | 两个用户/多个项目隔离；保存→求解→结果；断线/重启可恢复；解析题通过 |
| P2：面单元与建模 | CST/Q4、验证后的 shell/连接、网格、MPC、AI 只读/提案工具、二进制交付 | 面单元 patch test/收敛；梁壳连接通过；AI 不越权且可审阅 diff |
| P3：高级分析与优化 | 模态、P-Delta、谱/时程逐项、离散截面优化、资源调度 | 每类分析独立基准；优化最终方案完整复核且预算可控 |
| P4：专项扩展 | FEMaster 更多能力、实体/接触、拓扑、多目标、工程规范验算 | 每个插件独立兼容矩阵、许可证与数值验证包 |

每阶段均更新运行时 capabilities、契约和示例；不支持的 UI 入口应显示能力限制。迁移沿用当前项目 ID，将每个现有用户建立个人 tenant；需要回填和验权后再扩展组织成员，不能直接更改现有 projects 的访问规则。

P1 最小端到端验收建议：上传本文悬臂梁 → 保存 revision → 生成计划 → 异步运行 → 查询端位移/支座反力 → 显示变形 → 修改梁长生成新版本 → 旧结果继续可读且不会覆盖新模型；再用第二账号尝试读取所有 ID，必须被拒绝。

## 17. 待审阅决策与推荐默认值

这些事项不阻止本文成立，但实现前需要确定产品策略或补齐已有代码信息。

| 决策 | 推荐默认 | 待确认信息 |
| --- | --- | --- |
| 个人已有求解代码 | 先通过 adapter 接入与基准验证 | 代码位置、支持单元、许可证/依赖、已知问题 |
| 正式模型保存入口 | API 保存/发布；Supabase 直写仅草稿 | 是否必须保留前端直写正式模型 |
| 内部单位 | SI：N/m/kg/s/rad | 历史自定义 JSON 是否还有其他约定 |
| 首期引擎 | 自有 2D + 已验证 Pynite 3D frame | 自有 3D 是否已成熟到可先接入 |
| 本地数据库 | PostgreSQL，无需云账号 | 是否还需要无数据库服务的便携版 |
| 首期范围 | 线弹性静力与明确梁子集 | shell/模态是否必须成为首发功能 |
| AI 自动执行 | 授权预算内可运行；主模型修改默认新版本提案 | 允许自动改哪些变量、是否允许外部 AI 接收模型 |
| 规范与优化 | 先做结构响应/截面选型；规范插件独立 | 地区、规范版本、材料体系、设计目标 |
| 规模与保留 | 可配置资源与分级保留 | 典型模型、并发用户、成本预算与数据政策 |

## 18. 参考来源与证据边界

调研日期 2026-10-22。上游能力及版本需要在实际集成时再次固定；本文没有安装、执行或数值认证这些上游库。

- [Pynite 官方仓库](https://github.com/JWock82/Pynite)：项目定位、单元/分析与许可证入口。
- [Pynite 分析说明](https://pynite.readthedocs.io/en/latest/analysis.html)：线性、一般迭代与 P-Delta 的不同调用语义。
- [Pynite FEModel3D](https://pynite.readthedocs.io/en/stable/FEModel3D.html)：对象建模和结果入口；stable 与 latest 可能不同版本。
- [FEMaster 官方仓库](https://github.com/Luecx/FEMaster) 与 [Wiki](https://github.com/Luecx/FEMaster/wiki)：C++ 引擎、CLI、平台与输入输出边界。
- [SciPy 稀疏线性代数](https://docs.scipy.org/doc/scipy/reference/sparse.linalg.html) 与 [优化](https://docs.scipy.org/doc/scipy/reference/optimize.html)：数学库接口范围。
- [FastAPI 后台任务](https://fastapi.tiangolo.com/tutorial/background-tasks/)：重计算与独立工作系统的边界。
- [PostgreSQL 行级安全](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) 与 [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security)：数据访问控制。

任务协议、数据库布局、结果 manifest、部署 profile、AI 权限和优化流水线是本项目的设计建议，不能解释为上述开源项目原生提供的功能。
