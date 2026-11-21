> R30 spectrum release-readiness 2026-11-16: separate selected Windows/local modal-spectrum gate READY_FOR_REVIEW; original S2/S3 declarations unchanged and still pass. Current spectrum/CSV installed restore1 passed188.65s; operator checks9 passed. Exact-source native2814/frontend225 reused; consolidated102 distinct PG/30 profiles including15 browser workflows. All three full-G1 checks remain closed; overall R30 PARTIAL. User DB/main runtime untouched. See [spectrum runbook](docs/release/spectrum-Windows-local.md) and [audit](../plans/native-completion-2026-11-01/implementation-notes/R30-spectrum-release-audit.md). Clean-machine installation smoke test remains next.

2026-11-06 current qualification: [R30-S1 Windows/local static](docs/release/S1-Windows-local.md) is READY_FOR_REVIEW within its explicit scope; full G1 and R30 overall remain PARTIAL. Current core calculation/installation/acceptance is native-only; retained vendor interfaces and old M-module requirements below are historical, with no vendor execution or FEMaster integration. Current capabilities/evidence/limits and old-M/new-R mapping are bound in the [R30 declaration](examples/native-completion/R30/profile.json) and [record](../plans/native-completion-2026-11-01/implementation-notes/R30.md).

# 2D / 3D FEA 后端开发计划

2026-10-31 后续扩展：本地原生时程与材料非线性子阶段已实现，包含串联端铰、
金属J2分层壳及推覆；M26/M28总体PARTIAL。小应变材料塑性与几何二阶耦合、
RC损伤及生产任务接线另验。见[实施记录](implementation-notes/M28-native-inelastic.md)。

2026-10-31 第四/第五步增量：已实现本地原生质量/模态、空间 EB 初应力二阶及
SRSS/CQC 反应谱内核。M25/M26/M27 为 PARTIAL，生产计划/Worker/query 接线与
大型稀疏模态、壳几何刚度另验。见[本轮记录](implementation-notes/M25-M27-native-advanced.md)。

M23 面几何扩展（2026-10-29）：继续交付三角膜及一般凸平面 Q4/MITC4 子集，
不启动动力或一般曲壳。矩形 policy 保留，M23 整体 PARTIAL；代码、独立基准、
生产回执与运行时未验风险见[说明](implementation-notes/M23-planar.md)。

M23 其他面单元继续实施（2026-10-29）：新增独立矩形 Q4 膜、Adini 薄板和
Q4+Adini 薄壳，沿用自有统一稀疏求解与必要后端集成。几何与高级分析边界仍
单独验收，M23 整体 PARTIAL，实际证据见 [后续说明](implementation-notes/M23-surfaces.md)。

M23 继续实施（2026-10-28）：已实现自有平面矩形 MITC4/Shell-Thick 与空间 EB
共节点统一静力、面荷载/应力恢复、冻结生产接线与独立检查。M23 整体 PARTIAL，
其他壳 formulation/几何、MPC、动力及 M24 Timoshenko 生产仍须独立验收。
见 [M23 note](implementation-notes/M23.md)，其他模块的历史状态与计划不因此改写。

M24 本对话更新（2026-10-28）：用户已明确恢复自有三维开发。首期空间 EB
线性静力内核及后端接线已实施，模块 PARTIAL；下一自有内核子阶段为显式剪切
截面/formulation、Timoshenko 一致荷载与场/质量。其他模块计划不因本次变更启动。
当前交付见 [M24 note](implementation-notes/M24.md)，此前 M24 延期记录保留为历史。

状态：供审阅的设计与实施计划。设计日期：2026-10-22；实施进度更新：2026-10-28。

实施进度以 [implementation-status.md](implementation-status.md) 和 [开发日志](development-log.md) 为准。M20/M21首期二维范围保持READY_FOR_REVIEW。M22整体PARTIAL；二维Equal/XY diaphragm/Body离线与生产，以及原模型连接发现/既有adapter边界核验子阶段READY_FOR_REVIEW（非ACCEPTED）。新增14个连接profile、只读鉴权revision报告API/SDK/CLI，区分共用DOF、独立转角、局部释放和不同ID重合候选，不自动修改模型。1475完整普通（JUnit416.558秒）通过；196项真实PG17.11专项跨两轮覆盖：首轮30分钟超时前151项日志通过，剩余45项补跑全部通过（尾轮JUnit329.807秒），不是196项单轮全绿。70前端+5API示例/local构建通过；首次386收集/190 deselected，尾轮341 deselected，browser未收集。七组独立解析实际求解/安装CLI和五组关闭边界通过，十项新真实PG验证含检查期间撤权和无分析副作用；210源双目标strict mypy/Ruff340文件、199schema/45路径/234TS、base31/full52及67包锁通过。Body数学/独立质量/共享后处理及Pynite engine源码pin保持；报告不选择求解器或认证稳定性。空间MPC、MPC+plane/shell/solid、混用/重叠组及未验组合继续关闭；下一M23精确formulation评估/ADR，实际壳能力另验。3D仍PyniteFEA3.2.0，自有M24延期，G1/G2及既有未验平台/云/S3边界保持。见[连接note](implementation-notes/M22-connections.md)、[契约](docs/connections.md)及[回执](examples/connections/acceptance.json)。其余正文为目标设计。

本文将 [Architecture.md](Architecture.md) 与 [Agent.md](Agent.md) 转换成可执行工作分解、模块依赖、集成顺序和验收门槛。配套 [ModulePrompts.md](ModulePrompts.md) 提供 37 个模块的代码生成提示词；[公共提示词](prompts/00-common.md) 对每个模块生效。

本计划最初只交付 Markdown 计划和提示词，模块初始均为 NOT_STARTED。后续代码与实际验证以状态表和模块 note 为准，提示词存在本身不表示实现或测试完成。个人已有后端代码的接入可能改变工作量与顺序。

## 1. 交付目标与默认决策

交付一个支持多用户、多项目的 Python 结构计算平台：前端/外部程序提交模型 JSON，后端发布不可变版本；计算请求绑定版本和计划，Worker 从数据库读模型执行，结果以 summary、manifest 与数值切片提供给前端和外部 AI。

默认技术方向沿用 Architecture，不在每个模块重新选型：

- 计算：NumPy/SciPy 自有内核，Pynite 经验证子集；FEMaster 可选外部 C++ adapter。
- 服务：FastAPI + 分层 application/domain，重计算进独立 Worker。
- 持久化：PostgreSQL JSONB + 关系元数据，初期数据库持久队列。
- 文件：本地私有 DATA_DIR 或云私有对象存储，结果不可覆盖。
- 契约：SI 单位、版本化 schema/OpenAPI、稳定错误、明确能力与数值质量。
- 部署：Windows/Linux 本地可安装，无 Docker/云账号必需依赖；云端相同业务代码。
- AI：类型化工具与模型提案，受主体权限、工程参数、预算和外传策略约束。
- 优化：先离散截面，再连续尺寸和专项扩展；最终候选真实 FEA 复核。

尚未明确的实际规范、材料强度、设计限值、图纸比例或个人代码位置，不能被实现者猜测为事实。可独立工作的部分先完成，影响工程含义的步骤保留明确缺项。

## 2. 工作分解原则

一个模块的交付不是“生成几个目录”，而是接口、实际行为、验证证据和后续可用的交付物。复杂数学/可靠性模块应内部切片，逐步接入同一系统。

模块编号用于稳定引用，不表示必须 M00→M36 机械执行。例如 M36 是 P1 发布必需项，应在 M18 后、P1 发布前完成；M35 在 P2 做大结果基础，P3 再接时程。

不一次性让代码生成器实现整个后端。推荐每次明确一个模块或一个复杂模块的子阶段，执行后审阅代码和验证证据，再继续。是否由多人协作是项目安排，本文不要求自动派生 Agent 或同时修改共享契约。

相对工作量 S/M/L/XL 只用于拆分：

| 分档 | 含义 | 使用方式 |
| --- | --- | --- |
| S | 以盘点/有限配置为主 | 可作为一次明确交付 |
| M | 边界明确的基础设施或接口模块 | 按实现、测试、联调拆分 |
| L | 多个持久接口或需跨模块联调 | 切成 2–4 个可验证子阶段 |
| XL | 数值算法、复杂状态/并发或领域专题 | 先形成小基准闭环，再逐能力扩展 |

不将分档直接换算为固定天数。M00 后依据已有代码复用率、人员经验、单元范围、可用测试数据和真实模型规模估算；P1 前以实际吞吐与缺陷率校正。可以使用 1–2 周迭代节奏管理审阅，但这不是每个 XL 模块能在一次迭代内完成的承诺。

## 3. 阶段发布与退出条件

### P0 / G0：契约与工程基线

模块：M00–M03。

交付：

1. 个人既有代码、前端输入/单位/截面轴的盘点和 ADR。
2. 可安装的 Python 工程及最小配置/测试入口。
3. canonical model、分析/结果/权限 ports、schema 和 hash 规范。
4. 当前 2D v1 / 3D v2 导入器和完整属性库快照。

G0 验收：

- 至少一份完整 2D、一份完整 3D 与多份错误 fixture 能规范化/定位错误。
- 混合单位、J 缺失、局部端释放、2D 体力与 3D 面牵引有独立测试。
- 来源、规范模型、分析模型和结果身份分清；未实现能力不会自动出现。
- Python 安装、导入、基础检查在约定平台有真实证据。

### P1 / G1：真实可运行闭环

模块：M04–M18，加 M36。M18 的日志/测试骨架可以早期逐步建立，最终发布检查在 M36 完成后运行。

首期功能边界：

- 自有 2D 桁架/Euler–Bernoulli 梁静力。
- 经验证 Pynite 3D frame 子集。
- 节点/均布杆荷载、明确的自重、基础支座/释放、静力组合与包络。
- 项目/版本、计划、持久 job/attempt、取消、结果 summary/切片、下载。
- Python SDK、前端最小连接、本地无云运行、非生产云部署。
- 多租户隔离、故障恢复、备份恢复和可追溯结果。

尚不支持 shell/MPC/模态的 P1 部署可以保存这些输入但必须明确阻止对应求解。不能通过删除这些对象使原模型“可运行”。

G1 验收分为：

| Gate | 内容 |
| --- | --- |
| G1-N | 2D/3D 数值解析题、单位/轴/释放/自重、统一结果通过 |
| G1-D | 保存/版本/ETag、任务/lease/fencing/发布、结果完整性通过 |
| G1-S | 两租户多项目，API/RLS/事件/缓存/文件的权限验证通过 |
| G1-L | Windows/Linux 本地安装、断网基本功能、进程停止/恢复通过 |
| G1-U | 真实前端/SDK 保存→计算→结果，刷新恢复与版本错配防护通过 |
| G1-R | 备份/恢复/GC 演练、配置/日志脱敏和非生产部署通过 |

API 可用但 G1-U/G1-L 未通过时只能称“后端预览可用”，不能宣称完整本地产品已交付。

### P2 / G2：面单元、约束、建模和 AI 工具

模块：M19–M23、M29 的只读/提案/授权静力路径、M35 的大型静态结果基础。M24 按需要启动，非 P1 必需。

交付平面应力/应变、可验证分析网格、Equal/楼板/Body 子集、明确 shell formulation、参数化建模提案与 AI 读/改/算闭环。各能力依次通过数学验收，不要求一次上线所有 shell behavior。

G2：patch test/网格收敛/梁壳连接、约束反力、原对象映射、proposal 并发控制、AI 越权/注入/证据和大型结果内存限制通过。shell 子集不足时标注具体未完成项，不能以 P2 名义概括全支持。

### P3 / G3：动力、二阶与结构优化

模块：M25–M28、M30，扩展 M29/M35；M24 可按自有引擎发展需要加入。

先完成质量与模态，再分别完成谱和时程；二阶走独立静力路径。截面响应优化可在 P2 基础上提前开发，不需等待全部动力功能，但如果 study 约束包含频率/二阶，必须等对应能力验收。

G3：质量来源/模态参与、谱统计语义、时程时间轴/积分、二阶收敛、候选预算/恢复/最终复核分别通过。没有 M32 规范插件时只称“响应约束优化”，不得称“满足全部设计规范”。

### P4 / 专题 Gate：扩展能力

模块：M31–M34。按产品需求独立立项和验收，不阻塞 P1–P3 的明确子集发布。

- M31：FEMaster 接入后仍逐个开启静力/特征值/实体/其他分析。
- M32：先确定规范、版本、材料与验算范围，再实现具体规则。
- M33：先证据/比例/校准/确认，再增加图纸自动识别。
- M34：形状、拓扑、代理三个独立专题；默认先小型已验证问题。

只完成插件框架、识别数据管线或优化 schema 时，应标 PARTIAL；不宣称已完成规范验算、自动工程建模或拓扑设计。

## 4. 模块总表

表中为最低技术依赖；依赖的特定功能仍需真实验收。共同契约和公共提示词对所有模块适用。

| 模块 | 名称 | 阶段 | 前置模块 | 工作量 |
| --- | --- | --- | --- | --- |
| [M00](prompts/M00-inventory-decisions.md) | 已有代码盘点与架构决策 | P0 | 无 | S |
| [M01](prompts/M01-project-foundation.md) | Python 工程、配置与基础 CLI | P0 | M00 | M |
| [M02](prompts/M02-domain-contracts-units.md) | 领域模型、单位与版本化契约 | P0 | M01 | L |
| [M03](prompts/M03-frontend-importers-sections.md) | 前端导入器与材料截面库 | P0 | M02 | L |
| [M04](prompts/M04-database-repositories.md) | 数据库、迁移与 Repository | P1 | M02 | L |
| [M05](prompts/M05-identity-authorization.md) | 身份、租户、项目权限与 RLS | P1 | M04 | L |
| [M06](prompts/M06-projects-model-revisions.md) | 项目、模型与不可变版本 | P1 | M03, M04, M05 | L |
| [M07](prompts/M07-validation-compilation.md) | 模型验证与分析模型编译 | P1 | M02, M03 | L |
| [M08](prompts/M08-solver-registry-plans.md) | 求解器注册、能力与分析计划 | P1 | M02, M07 | M |
| [M09](prompts/M09-native-2d-frame.md) | 自有 2D 桁架和梁静力内核 | P1 | M07, M08 | XL |
| [M10](prompts/M10-pynite-3d-frame.md) | Pynite 3D 框架适配器 | P1 | M03, M07, M08 | L |
| [M11](prompts/M11-postprocessing-quality.md) | 统一后处理、组合与数值质量 | P1 | M09, M10 | L |
| [M12](prompts/M12-artifact-storage.md) | 本地与云端结果文件存储 | P1 | M02, M04, M05 | M |
| [M13](prompts/M13-durable-jobs.md) | 持久任务、租约与预算调度 | P1 | M04, M05, M06, M08 | XL |
| [M14](prompts/M14-isolated-workers.md) | 计算 Worker、隔离与原子发布 | P1 | M11, M12, M13 | XL |
| [M15](prompts/M15-rest-events-results.md) | REST API、SSE 与结果查询 | P1 | M06, M08, M12, M13, M14 | L |
| [M16](prompts/M16-sdk-frontend-integration.md) | Python SDK 与前端最小集成 | P1 | M15 | L |
| [M17](prompts/M17-local-cloud-deployment.md) | 本地安装、云部署与运行 CLI | P1 | M01, M05, M14, M15, M16 | L |
| [M18](prompts/M18-observability-release-tests.md) | 可观测性、安全及发布验证 | P1及持续 | M15, M17 | L |
| [M19](prompts/M19-model-proposals-templates.md) | 模型命令、提案与参数化建模 | P2 | M06, M07, M15 | L |
| [M20](prompts/M20-plane-continuum-elements.md) | 2D 平面应力和应变单元 | P2 | M09, M11 | XL |
| [M21](prompts/M21-analysis-meshing.md) | 分析网格与结构对象映射 | P2 | M07, M12, M20 | XL |
| [M22](prompts/M22-mpc-connections.md) | 多点约束与混合结构连接 | P2 | M07, M09, M11 | XL |
| [M23](prompts/M23-shell-elements.md) | 板壳单元与梁壳混合分析 | P2 | M10, M11, M21, M22 | XL |
| [M24](prompts/M24-native-3d-timoshenko.md) | 自有 3D 梁与 Timoshenko 扩展 | P2/P3可选 | M09, M10, M11, M22 | XL |
| [M25](prompts/M25-mass-modal-analysis.md) | 质量源、质量矩阵与模态 | P3 | M09, M10, M11, M22 | XL |
| [M26](prompts/M26-second-order-unilateral.md) | 二阶与单向受力非线性 | P3 | M10, M11, M14, M22 | XL |
| [M27](prompts/M27-response-spectrum.md) | 反应谱与模态组合 | P3 | M11, M25 | XL |
| [M28](prompts/M28-modal-time-history.md) | 线性模态时程 | P3 | M11, M25 | XL |
| [M29](prompts/M29-ai-orchestrator-tools.md) | AI 编排、工具网关与证据 | P2/P3 | M15, M16, M19 | L |
| [M30](prompts/M30-section-optimization.md) | 截面选型与尺寸优化 | P3 | M11, M13, M14, M19 | XL |
| [M31](prompts/M31-femaster-adapter.md) | FEMaster 外部引擎适配 | P4可选 | M08, M11, M12, M14, M21, M22 | XL |
| [M32](prompts/M32-design-check-plugins.md) | 规范验算插件与设计指标 | P4专题 | M02, M03, M11, M15 | XL |
| [M33](prompts/M33-drawing-to-model.md) | 图纸证据到结构模型 | P4专题 | M19, M21, M29 | XL |
| [M34](prompts/M34-shape-topology-surrogates.md) | 形状、拓扑及代理优化 | P4专题 | M20, M21, M30 | XL |
| [M35](prompts/M35-large-results-reports.md) | 大型结果、时程分块与报告 | P2/P3 | M11, M12, M15 | L |
| [M36](prompts/M36-lifecycle-recovery.md) | 数据生命周期、备份与恢复 | P1及持续 | M06, M12, M13, M17, M18 | L |

## 5. 推荐执行顺序

### 5.1 首期单人默认顺序

```text
M00 → M01 → M02 → M03                         G0
M04 → M05 → M06
M07 → M08 → M09 → M10 → M11                  数值闭环
M12 → M13 → M14 → M15                        后端异步闭环
M16 → M17 → M18 → M36                        集成、部署、恢复
运行 G1-N/D/S/L/U/R 验收 → 发布明确 P1 子集
```

这个顺序满足依赖但不要求每一步都独占开发时间。日志/权限/测试从对应基础模块就开始实现，M18 负责整合和发布验证，不是首次添加测试。

### 5.2 后续顺序

```text
建模：M19 → M29（只读、提案、授权静力）
面单元：M20 → M21；M22 → M23（还需 M21）
结果：M35（先静态/大模型，后动力）
自有扩展：M24（可选）
动力：M25 → M27 / M28
二阶：M26
优化：M30 → M29 优化工具；按 study 需要接 M25/M26/M32
专项：M31 / M32 / M33 / M34（按各自依赖和实际范围）
```

### 5.3 依赖示意

```mermaid
flowchart TD
  A[M00-M03 契约与导入] --> B[M04-M06 数据与权限]
  A --> C[M07-M11 编译与静力]
  B --> D[M12-M14 文件与任务运行]
  C --> D
  D --> E[M15-M17 API SDK 部署]
  E --> F[M18 + M36 发布与恢复]
  B --> G[M19 提案与模板]
  C --> H[M20-M23 面网格与连接]
  C --> I[M25 质量与模态]
  I --> J[M27 谱 / M28 时程]
  C --> K[M26 二阶]
  G --> L[M29 AI 工具]
  E --> L
  G --> M[M30 截面优化]
  D --> M
  M --> N[M34 高级优化]
  H --> N
  E --> O[M35 大结果与报告]
```

示意图用于阅读，完整精确依赖以模块表为准。例如 M25 还需要 M22，M31/M32/M33 的依赖见各模块提示词。

### 5.4 多人协作时的代码责任

若项目安排多人协作，先冻结 M02 的契约和 M08 的 adapter 边界，再按数据库/数值/基础设施/客户端分工。共享 schema、迁移编号和公共结果字段由指定维护者审阅，避免两个模块各自创建 CanonicalModel、JobStatus 或新的 API 路径。

每次交接提供接口版本、fixture、可运行命令与未完成项。不要把只存在测试 stub 的依赖当作真实可交付服务；集成 gate 必须用实际组件。

## 6. 接口冻结与模块归属

| 契约或资源 | 主要维护模块 | 消费模块 | 约束 |
| --- | --- | --- | --- |
| CanonicalModel / schema / SI / hash | M02，导入映射 M03 | 全部 | 版本化变更，不以库对象代替 |
| AnalysisModel / DOF / EntityMap | M07，网格 M21，MPC M22 | 各 solver / 后处理 | 分析 ID 与源 ID 明确 |
| SolverAdapter / capabilities / plan | M08 | M09/M10/M24–M28/M31 | 组合能力而非粗略维度布尔值 |
| DB session / migration / UoW | M04 | 所有持久应用服务 | 子模块扩表走迁移，不自建数据库入口 |
| Principal / ProjectScope / RLS | M05 | HTTP / Worker / Agent | 身份不来自请求 JSON |
| Revision / ETag / branch | M06 | planner / Worker / proposal / study | 正式版本不可变 |
| ResultBundle / quality / manifest | M11 | M12/M14/M15/M35 | 单位、位置、符号、有效性完整 |
| ArtifactStore / storage metadata | M12 | Worker / query / report / GC | 私有、不可覆盖、完整性校验 |
| Job / lease / attempt / budget | M13 | M14/M15/M29/M30/M36 | DB 真相、有限重试、fencing |
| Worker / 发布事务 | M14 | 所有耗时计算/导出 | 一次可见发布，旧 attempt 不覆盖 |
| OpenAPI / 错误与 SSE | M15 | M16/M29/外部程序 | 实际 route 生成，不维护伪接口 |
| Proposal / typed model commands | M19 | M29/M30/M33/M34 | dry-run + 授权 + CAS |
| DesignCheck | M32 | M30/M29/报告 | 规范和假设显式，覆盖范围明确 |

M02 定义端口的最小数据形状，后续主维护模块补齐行为；必要契约扩展应同一变更更新生产者、消费者和测试。不能为了避免依赖而复制公共类型。

## 7. 建议迭代包

每个迭代包可包含多个内部提交，但结束时有可运行演示，而不只是组件数量。

| 包 | 主要模块/子阶段 | 可演示结果 |
| --- | --- | --- |
| I0 | M00–M03 | 旧 2D/3D JSON 规范化与缺项定位 |
| I1 | M07–M11 的最小静力 | Python 调用求解悬臂/空间梁并查看质量报告 |
| I2 | M04–M06、M12 | 两用户保存版本，私有文件与权限可验证 |
| I3 | M13–M15 | 真数据库异步任务、取消、失败恢复、结果查询 |
| I4 | M16–M18、M36 | 本地安装/前端/SDK/备份恢复完整闭环 |
| I5 | M19、M29 首步 | 自然语言/结构化模板生成可审阅提案，读取真实结果 |
| I6 | M20–M23、M35 首步 | 平面/壳的选定子集与按需数值显示 |
| I7 | M25–M28 分项 | 模态、谱、时程和二阶各自真实基准 |
| I8 | M30、M29 扩展 | 有预算的截面候选搜索与最终复核 |
| IX | M24、M31–M34 选做 | 每专题独立验证和发布 |

这是审阅/演示分组，不是绕过依赖的替代执行顺序。I1/I2 可调整先后；接口已定义但真实依赖未接入的阶段不能称“平台端到端完成”。

## 8. 统一完成定义

模块进入 READY_FOR_REVIEW 至少满足：

1. 范围内真实代码可执行，主要功能不是 pass、TODO、固定假值或永远不可达的分支。
2. 公共接口、schema/error/capability 与架构一致，输入/输出与示例可对应。
3. 有相应单元、数值、契约、权限或可靠性验证；期望值有独立依据。
4. 依赖锁定，安装/运行步骤真实；操作系统和云 provider 未验证项明确。
5. 数据/接口迁移有兼容与恢复方案，不静默破坏旧项目。
6. 有具体示例、变更摘要、实际运行命令/结果与已知限制。
7. 更新实施状态与模块 note，列出下游依赖可以使用的确切能力。

ACCEPTED 表示项目实际审阅接受，生成器不能自行假称用户批准。文档/骨架完成不等于模块完成；高级模块某个子阶段完成可标 PARTIAL，并独立发布已验证子能力。

## 9. 验证数据与基准包

### 9.1 首期必备模型

- 轴向拉杆：PL/EA，验证单位、坐标和反力。
- 2D 悬臂集中力：PL³/(3EI)，验证端位移/转角/反力/端内力。
- 简支均布梁：验证等效荷载、端释放、弯矩与非线性形状插值。
- 非零支座位移小框架：验证消元右端、恢复及约束反力。
- 3D 梁：轴向、两个弯曲方向、圆杆扭转与旋转截面。
- 多工况与包络：控制工况不同、零基线和单位显示。
- 错误模型：无支座、零长度、缺 J、错误单位、非法引用/释放与不支持 MPC。

### 9.2 扩展基准

- CST/Q4 的 patch test、刚体运动及网格细化。
- 薄/厚板壳选定 formulation、法向/上下表面、梁壳连接。
- 刚性楼板偏心转动、Body、重复/矛盾约束。
- 单/多自由度模态、重根/无质量 DOF、参与质量。
- 反应谱 SRSS/CQC、时程积分解析解/步长收敛。
- 二阶线性极限、单向构件切换与不收敛。
- 可穷举的截面优化目录、无可行解、预算中断与恢复。
- 拓扑/设计规范等专题另建来源明确的基准，不套用普通梁算例认证。

### 9.3 容差与证据

不统一写一个相对误差阈值套用全部问题。基准记录解析误差、离散误差、求解残差、条件数/尺度和平台信息；零值用绝对容差，单位/自由度分别归一化。网格近似问题主要看收敛，近重模态看子空间而非单个向量。

Pynite/FEMaster 交叉比较只是一种证据；二者一致不能单独证明正确。测试 expected 不能由同一被测实现现场生成。

## 10. 关键风险及解决责任

| 风险 | 首个处理模块 | 发布前证据 |
| --- | --- | --- |
| 2D/3D 混合单位、材料库丢失 | M02/M03 | 单位/导入 fixture |
| 截面轴、J 与剪切参数不完整 | M03/M10/M24 | 非正方形/扭转基准与拒绝缺项 |
| 模型继续编辑影响运行输入 | M06/M13/M14 | 固定 revision 并发测试 |
| 跨租户 ID/文件/事件泄露 | M05/M12/M15/M18 | 真实 RLS/API 多租户测试 |
| 重试和旧 Worker 重复发布 | M13/M14 | lease/fencing/故障注入 |
| 长计算阻塞 API、BLAS 过度并发 | M14/M17 | 隔离与资源测量 |
| 前端 local 仍依赖 Supabase | M16/M17 | 断网、无 Supabase 配置验收 |
| 壳面图形误当分析网格 | M21/M23 | Jacobian/兼容拓扑/收敛 |
| 谱峰值/非线性错误组合 | M11/M26/M27 | 禁止组合反例 |
| 自重与质量重复 | M03/M25 | 贡献清单与独立质量核查 |
| AI 猜测/越权/结果造假 | M19/M29 | 工具策略、证据、注入回归 |
| 优化通过改条件得到虚假最优 | M30/M32/M34 | 保护域、固定规则、最终复核 |
| 备份只有 DB、结果丢失 | M36 | DB+artifacts 真实恢复 |
| 未知已有代码导致重写浪费 | M00 | 接口/能力/测试 inventory |

## 11. 状态、评审与变更管理

实施开始后由 M00 创建 backend/implementation-status.md，字段建议如下：

```text
module_id | scope/substage | status | code_revision
contract_versions | tests_run | unverified_items
review_evidence | blocking_dependencies | next_action
```

每模块 note 放在 backend/implementation-notes/<模块ID>.md，包含实际代码路径、行为、契约、测试、依赖版本、数值误差、已知问题和交接。现有模块 note 已随实际实施创建，仍不得把本计划的目标要求当成验证证据。

共享接口或物理假设变化时先记录 ADR/决策，再更新受影响 schema、导入器、适配器、结果与客户端。文档与实现冲突不能悄悄择一：按实际用户决策修正，说明影响的旧数据和基准。

评审重点是：物理/数值是否正确、版本/权限/并发是否可靠、结果能否回源、错误是否会误导用户。代码风格重要但不能替代这些检查。

## 12. 实际使用提示词的方法

1. 先打开 [提示词索引](ModulePrompts.md)，选择依赖已满足的模块。
2. 将模块文件全部内容交给能访问仓库的编码助手；它应按链接读取公共规范和架构。
3. 对 M00 先进行盘点；之后每次实施一个模块或明确子阶段。长期工作可在相同上下文继续，但仍复核代码状态。
4. 运行实际验收，检查 implementation note；未完成部分保留 IN_PROGRESS/PARTIAL/BLOCKED。
5. 通过前置验收后继续下一模块；阶段末执行完整 Gate，不因为单个 prompt 返回“完成”而自动发布。

可以直接使用以下启动指令：

```text
请读取 backend/prompts/00-common.md 和
backend/prompts/M00-inventory-decisions.md，
按提示词完成 M00 的真实盘点与交付，保存文件并验证。
本次只完成 M00，不开始后续模块；已有未提交修改需要保留。
```

若重新生成某个已经实现的模块：

```text
请读取当前实现、implementation note、公共提示词和本模块提示词，
先确认剩余验收缺口，再补齐代码与必要测试。
保留已通过的行为与用户修改，不按旧提示词整体覆盖已有实现。
```

## 13. 实施前需要确认但不阻塞文档的事项

- 个人已有 Python 求解代码位置与可复用能力。
- 首发是否必须包含 shell/模态，还是接受 P1 梁静力闭环。
- 典型节点/单元/工况/时程规模、并发用户、内存与存储预算。
- 部署目标和本地 Windows/Linux 支持优先级。
- 规范/版本/材料体系、优化变量与工程限值。
- 是否允许模型或图纸传到外部 AI，以及可自动应用的修改范围。

在尚未获得这些信息时，按本文默认方向实现通用基础与可验证子集；涉及真实工程假设或未知规范的依赖步骤应明确等待输入。

