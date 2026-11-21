# M08 能力注册与分析计划

日期：2026-10-23。M08 实现 registry/matcher/planner 与授权预览；M09/M10 已接入经过真实解析验证的 `native-2d` 与可选 `pynite-3d` raw 子集，详见 [native-2d.md](native-2d.md) 和 [pynite-3d.md](pynite-3d.md)。默认 allowlist 为空；显式配置后仍需安装版本、初始化和验收全部通过才暴露能力。M11 统一归一化/质量认证尚未实施。

## 注册与验收

`solvers/base.py` 是唯一 SolverAdapter 协议，application ports 重导出同一个类型。生命周期为 initialize/capabilities/validate/prepare/solve/normalize_results；initialize 必须幂等且不求解，validate 只检查编译输入和参数，HTTP planner 不调用 prepare/solve/normalize_results。normalize_results 是 adapter 到 M11 的接口，质量判据仍由 M11 实施，不能自行伪造 passed。

部署代码显式构造 Registration，固定 engine/engine_version/adapter_version/postprocessor_version、factory 和验收函数；不接收客户端 Python 路径，不扫描安装包的 README。生产 registration 还须声明真实安装 distribution，其安装版本必须匹配固定引擎版本。内置引擎以后同样须使用明确的实际分发版本。`FEA_SOLVER_ALLOWLIST` 为空时不初始化任何引擎。

初始化后，可信验收函数必须返回 VerificationReceipt：精确 capabilities SHA256、所有唯一 rule_id、验收套件版本及证据 artifact hash。注册器拒绝空规则、旧 M02 的无元素/材料/分析声明、错误版本或不匹配 receipt；异常详情不进入对外诊断。Receipt 只是可信部署证据引用，不是签名或自动数学证明。M09 使用实际解析探针与源文件 hash 生成证据，M10 使用32项真实独立解析观测及本地/上游源码hash；不能照抄测试 fixture 的 receipt。

能力读取/选择/执行检查会重新检查初始化状态与 descriptor hash；引擎消失或能力变化后不再暴露。安装、初始化、验收失败和 allowlist 排除都有稳定候选原因。test_only registration 在普通 registry 中完全排除，必须显式 `test_mode=True` 才能使用。测试适配器代码只存在于 `tests/solver_helpers.py`，不会进入 wheel。它的 prepare/solve/normalize_results 全部明确拒绝，没有假数值结果。

## 需求与整规则匹配

每条 CapabilityRule 是一个经过联合验收的兼容集合。以下需求必须由**同一条规则**覆盖：

| 字段 | 例子/语义 |
| --- | --- |
| dimension | 2 或 3 |
| elements | `frame2d:euler_bernoulli`、`surface:plane-stress`；节点数/材料参数的进一步限制由 validate 检查 |
| materials | canonical 材料 kind，例如 `isotropic_elastic` |
| constraints | `global_fixed`、`prescribed_displacement`、`mpc:Equal`、`local_end_release:RY` |
| loads | `nodal:global`、`uniform_frame:local`、`body_force:global`、`self_weight` |
| analyses | `linear_static`、`linear_add`、`envelope` 等 |
| mass | `mass_source`、`element_self_mass`、`from_loads` |
| outputs | 明确字段名，例如 `nodal_translation` |

表中是词汇，不表示已有对应求解能力。收集整个冻结模型的已声明特征，包括未被请求工况使用的荷载、质量和约束；当前 M07 也检查整个模型。不会删掉 shell/MPC 或不支持的工况来让 frame 请求通过。独立 frame 和 plane 规则不构成混合规则；不同引擎也不能拆分耦合模型后拼接。显式联合规则还必须通过 M07 和 adapter.validate。

`explicit` 要求 engine、engine_version 和 adapter_version 三个完整固定值；不接受版本范围或 latest。`auto` 可给 allowed_engines，按 engine/version/adapter 的字典顺序从完整匹配候选中选择，返回 SELECTED、ELIGIBLE_NOT_SELECTED 和各候选排除原因。该排序是确定性选择规则，不是版本新旧或速度评价。请求 solver_options 是唯一名称的有限标量配置，必须通过所选 adapter.validate，未知选项不能被忽略。

## 冻结与散列

PlanInput 包含 AnalysisRequest、SolverSelection 和 PlanSettings。AnalysisPlan 保留 M02 字段，新增 execution；旧 JSON 的 execution=null 仍可读取，不能执行。

`execution` 固定 plan/hash/planner 版本、compiler/validator 版本、完整 CompileSettings、compiled_hash、显式元素 mesh 策略及 provenance、规范化 solver_options、需求、依赖闭包的 case DAG（含实际系数/模式）、实际预算、engine/adapter/recovery/postprocessor/result schema 版本、rule_id 和验收 receipt。适配器声明的 default_options 与请求覆盖值在生成 plan 时合并，所有有效设置进入 execution。原始 requested budgets 和输出也在 request 中冻结。当前不重新划分网格；compiled_hash 覆盖完整显式网格和 canonical snapshot。规范模型原有 hash 和数据库版本不变。

M09/M10 执行阶段为 `result_stage=raw`，必须使用实际 recovery_version、`postprocessor_version=null` 与实际 raw schema。Pynite 能力显式声明 `raw_schema_version=fea-pynite-raw/1.0`；原 native 能力未提供该扩展时沿用 `fea-native-raw/1.0`，保持历史 hash。不能虚构共享后处理版本。只有未来 certified 阶段才要求共享 postprocessor 和 fea-result/1.0。兼容字段在 None/空时省略，原 M08 fixture/hash 不变。编译仍保留显式物理元素；Pynite 若需连接内部节点，必须冻结 split_at_existing_nodes=true，并在 raw 结果保存实际子单元映射。

`fea-plan-json/1`：Pydantic JSON mode 后，排除顶层 plan_id/plan_hash，其余全部采用 Python 3.12 JSON、sort_keys=True、separators=(comma,colon)、allow_nan=False，UTF-8 SHA256，前缀 `sha256:`。case_ids/output_fields 去重排序，选项按名称、给定位移按 node/dof 排序；canonical entity 顺序由 M07 规范化。系数、坐标、连接等有序数据不重排。不声称 RFC 8785/JCS；跨语言生产 hash 前需验证 fixture。

plan_id 是随机引用，不影响 hash；revision_id/hash 进入 hash，因此相同内容的不同 revision 仍是不同计划。候选审阅信息在 PlanPreview 中，不参与执行 hash。M08 没有持久化 plan 或过期/任务生命周期；M13/M15 必须持久化原始冻结 payload/hash、绑定租户/项目并重新鉴权。

`require_frozen_adapter` 检查 plan hash、指定 revision、compiler、编译内容重新计算的 hash、完整 settings、精确引擎/adapter/postprocessor、receipt 和 test_only 属性。冻结版本失效报 PINNED_ENGINE_UNAVAILABLE，不 fallback；新规划可重新选择，但必须生成新计划。此函数不替代 M13/M14 的授权、租户隔离、最新配额检查、进程限制和计划来源验证，客户端自算 hash 不能授予执行权。

## 工况、预算与预估

请求必须有 case 和 output；闭包沿 M07 的拓扑序展开，同一 case 只保留一次。linear_add 只能叠加可线性相加的静力/线性组合，不能把 envelope 当有符号响应相加；依赖含 envelope 的嵌套 linear_add 同样拒绝。envelope 本身保留 envelope 语义，不假作线性求和。动态输入当前由 M07 明确拒绝。

wall_time_seconds、memory_mib、max_dofs 各取请求与可信租户策略限额的 min；DOF 超限不能生成计划。应用注入按 tenant_id 查询策略的函数；当前 HTTP factory 对所有租户使用受管理员配置的统一部署上限（默认 120s/2048MiB/50000 DOF），没有虚构数据库租户配额表。后续持久配额可替换同一 port。预算是执行上限，不是预计耗时/内存。没有测量 profile 时 ResourceEstimate 的时间/内存为 null，basis=unknown_no_measured_profile，仅返回实际 DOF 数。

## 实际 API 与示例

- `GET /api/v1/projects/{project_id}/capabilities`
- `POST /api/v1/projects/{project_id}/revisions/{revision_id}/analysis-plan-preview`

均需受认证主体的 `analysis:submit`。预览读取 PostgreSQL 指定 revision，通过仓库校验 hash，关闭事务后编译/匹配，不读取草稿或最新 library。数据库 revision 读取还受既有 RLS 的读取权限约束，服务凭据需同时允许 `model:read`。跨 tenant/project 的 revision 为 404；缺身份为 401，缺动作权限为 403，非法 JSON DTO 为 422。

请求见 [plan-request.json](../examples/plans/plan-request.json) 和 [native-raw-request.json](../examples/plans/native-raw-request.json)。200 表示已生成审阅报告；必须检查 `code=PLAN_PREVIEW_READY` 且 plan 非 null，`persisted` 始终 false。默认未启用引擎时返回 SOLVER_CAPABILITY_UNSUPPORTED/plan=null/candidates=[]；启用且验收通过的 native-2d 可返回 raw 计划。预览本身不求解、不持久化。M15另外提供持久化计划POST/GET与带ID/hash的任务提交，见[HTTP协议](api.md)；持久任务默认补齐共享后处理设置。

主要预览错误：PLAN_MODEL_INVALID（附 M07 issues）、PLAN_REQUEST_INVALID、PLAN_CASE_INVALID、PLAN_COMBINATION_INVALID、PLAN_BUDGET_EXCEEDED、SOLVER_VERSION_UNAVAILABLE、SOLVER_CAPABILITY_UNSUPPORTED。候选错误进一步区分 CAPABILITY_MISMATCH、ADAPTER_SETTINGS_UNSUPPORTED、ADAPTER_VALIDATION_FAILED、ENGINE_DISABLED/NOT_INSTALLED/VERSION_UNAVAILABLE/INITIALIZATION_FAILED/UNAVAILABLE、CAPABILITY_VERIFICATION_FAILED。执行交接另有 PLAN_INTEGRITY_INVALID、PLAN_MODEL_MISMATCH、PINNED_ENGINE_UNAVAILABLE。

运行 `uv run --no-sync pytest tests/contracts/solvers -q` 验证显式测试适配器的选择/hash；真实 PostgreSQL 测试使用 `scripts/run_postgres_tests.py`。固定 [测试计划 fixture](../examples/plans/TEST-ONLY-cantilever-plan.json) 是契约基线，明显标记 test_only，不能用于生产能力验收。
