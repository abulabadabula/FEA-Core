# 本地前后端 FEA 数据链路检查

检查日期：2026-11-01。范围：当前 Windows 工作区中的未提交前后端代码；不代表 GitHub 或 Vercel 当前版本。本次没有修改生产代码、补充后处理界面、提交或推送。

## 结论

**2D Frame、3D Frame 的线性静力计算链路已实测跑通，数据和本次解析基准一致；不能据此认定整个 2D/3D 建模功能已全部接入计算。**

通过的真实链路：实际构建前端 → 本地身份登录 → 打开项目及 2D/3D 工作区 → 导入前端格式模型 → Tools / Save & Analyze → Save revision → Review analysis plan → Submit reviewed plan → PostgreSQL 持久任务 → Windows 独立数值子进程 → 发布结果 → 浏览器、SDK、直接 HTTP API 回读。

浏览器测试使用合成模型和新建的临时数据库，不访问现有业务数据库，不访问云端服务。成功后临时服务已停止，数据库数据已清理，测试日志和回执保留。本次未创建可持续运行的个人开发安装，也未修改现有 `.env.local`。

## 真实计算结果

两题均为长度 3 m、弹性模量 200 GPa、端部向下 1 kN 的固定端悬臂梁，参考解为 `UY = -P L³ / (3 E I)`。

| 工作区 | 截面及引擎 | 解析 UY（m） | 浏览器回读 UY（m） | 结果 |
| --- | --- | --- | --- | --- |
| 2D | I = 8.33×10⁻⁶ m⁴；native-2d | -0.005402160864345739 | -0.005402161 | 通过 |
| 3D | 直径 100 mm 实心圆；PyniteFEA 3.2.0 | -0.009167324722093171 | -0.009167325 | 通过 |

浏览器表格以有限有效位显示，UI 数值按相对误差 2×10⁻⁶ 验收；SDK 原始结果按相对误差 2×10⁻¹¹ 与解析解比对。直接 HTTP API 的结果分量与 SDK 原始值完全相同。本次 3D 浏览器测试使用 Pynite 路径，没有将新 native-3d 引擎算作已完成 UI 联调。

## 已核验的数据语义

- 2D 原始前端模型通过 `frontend-fea2d-v1` 导入；3D 通过 `frontend-fea3d-workspace-v1`，同时携带 model 和完整 library。
- 导入测试覆盖 2D 的 kN/m²、3D 材料 MPa、截面 mm/mm²/mm⁴ 等到内部 SI 的转换；例如两种来源的 E 均归一化为 200×10⁹ Pa。
- 3D 截面属性、局部轴转角 degree → rad 和局部端释放有导入测试。缺少可靠 J 时拒绝完整导入，不以 Ix+Iy 猜测。
- 3D 浏览器用例验证完整材料/截面库随版本保存，计算仅使用已分配截面，不丢弃原始库。
- 模型、分析计划、任务和结果绑定不可变 revision/plan/hash；本地编辑、再次保存后，原结果仍显示其冻结版本，不被新几何冒用。
- 刷新后重新登录可恢复排队任务；2D 验证 SSE 续读，3D 验证 SSE 中断后轮询恢复。结果来自实际后端任务，没有模拟进度或数值。
- 浏览器 localStorage 不含测试登录令牌。

## 尚未完整接通的部分

| 项目 | 当前实际状态与影响 |
| --- | --- |
| 3D 常用非圆截面的 J | 前端 Section 数据结构和属性计算只提供 area、Ix、Iy，没有 J/来源输入。默认矩形、H 型等截面不能仅凭现有数据满足后端扭转参数要求。圆、圆管可走已实现的解析 J 规则。本次缺 J 导入测试确认返回 `SECTION_PROPERTY_MISSING`。 |
| 2D 纯 Area | 前端固定请求包含 `member_force`、`member_displacement`、`nodal_rotation`、`support_moment`。对稳定的纯面模型，即使启用 native-plane-2d，也因不存在这些梁/转动结果而返回 `SOLVER_CAPABILITY_UNSUPPORTED`；需按模型能力选择结果字段。这是请求协议问题，不需要先开发可视化后处理。 |
| 3D Shell | 后端默认 `shell_policy=reject`；前端未发送已验证的 shell policy。移除示例中的无关动力定义后，默认请求仍返回 `PLAN_MODEL_INVALID`，指出壳编译和面荷载策略未启用。后端存在新壳能力不等于前端已接入。 |
| Equal / Body / Diaphragm 等命名约束 | 后端默认 `constraint_policy=reject`，前端分析请求没有选择专用策略；本次没有验证这些模型的浏览器求解闭环。普通节点支座与命名多点约束不同。 |
| 动力分析、组合等 | 当前前端只提交 `linear_static` 和一个工况，没有提交模态、谱、时程或组合求解请求；定义能保存不等于可以从该面板计算。 |
| 错误可读性 | 前端把校验失败归为 `MODEL_VALIDATION_FAILED`，请求错误主要显示 code/trace，没有把后端 issues 的具体对象/字段诊断展开；会影响普通用户定位缺参或不支持功能。 |
| 常驻本地运行 | 默认示例 `FEA_SOLVER_ALLOWLIST=[]`，仅启动 Vite/API 不会自动具备可计算环境。需要初始化本地 PostgreSQL、身份、文件存储，配置引擎并启动 API/worker/scheduler。详见 `backend/docs/runtime.md`。 |

以上检查不证明任意模型稳定、网格足够精细或工程设计合格，也没有把后端独立数值能力当作前端全部已接通。

## 验证范围与证据

| 检查 | 本次结果 |
| --- | --- |
| 前端 local 模式生产构建 | 通过；仅有既有 bundle 大小提示 |
| 全部当前 frontend/tests/*.test.mjs | 70 通过 |
| 后端导入、workspace profile、编译、2D frame、Pynite 和共享后处理相关测试 | 245 通过 |
| 实际浏览器 / TCP API / PostgreSQL / Windows 数值进程 | 2 通过，无失败、无跳过，109.68 秒 |
| PostgreSQL | 17.11；隔离实例，运行后已停止 |
| Python / NumPy / SciPy | 3.12.10 / 2.5.4 / 1.18.1 |
| 浏览器 / Playwright | Edge 156.0.4314.50 / 1.62.1 |

可复核入口与本地回执（缓存不入版本管理）：

- `backend/tests/integration/db/test_web_workspace.py`
- `backend/scripts/browser_acceptance.mjs`
- `backend/.pg-test/run-f8739d269ce644eebace55dd79d2e613/pytest.xml`、`result.json`
- `backend/.pytest_cache/local-link-numerical-20261101.xml`
- `backend/.pytest_cache/local-link-static-boundaries-20261101.json`
- `backend/.pytest_cache/local-link-browser-20261101/`：本次浏览器回执和截图。

浏览器验收从导入标准前端模型开始；没有逐一手绘并求解所有 UI 命令组合。建模数据结构与绘图、编辑功能另有上述前端回归覆盖。云端身份、现有个人项目、Vercel 与远端后端部署不在本次范围。

## 后续建议（本次未实施）

优先补齐 3D 截面可靠 J 的录入/计算及来源记录，再根据模型类型生成正确的求解策略和结果字段，展示后端具体校验诊断。之后分别给纯 Area、Shell、命名约束建立同样的浏览器数值基准。无需先增加变形图、内力图等后处理页面。

## 补充：自有引擎替代验证

同日按用户要求进一步检查：可以将梁静力新计划改用 `native-2d` / `native-3d`，不依赖 Pynite 求解。上一轮浏览器测试仍采用其原有 `native-2d` / `pynite-3d` 配置，并不说明后端缺少自有三维引擎。

本次把同一批 `examples/clients/cantilever-fea2d.json`、`cantilever-fea3d.json` 经正式前端 importer 导入，执行真实自有 adapter 和共享结果质量检查。在整个验证进程中禁止导入 Pynite 及其 adapter，注册表仅开放 native-2d、native-3d：

| 引擎 | UY（m） | 与解析解的相对误差 | 质量 |
| --- | --- | --- | --- |
| native-2d | -0.005402160864345739 | 0 | passed |
| native-3d | -0.009167324722093181 | 1.11×10⁻¹⁵ | passed |

另运行自有 3D mechanics / pipeline 专项，67 项通过，包括独立解析、局部轴/释放、CLI/隔离执行，以及禁止 vendor import 的检查。回执位于 `backend/.pytest_cache/native-frontend-source-20261101.json` 和 `native3d-check-20261101.xml`。

仅启用 native-3d 的真实 PostgreSQL/API/Windows Worker 专项另有 5 项通过（78.24 秒）：节点荷载、均布荷载、支座沉降、端释放四类真实结果发布与读取，以及机构模型拒绝发布。回执为 `backend/.pg-test/run-1288fdb982a14dd69a81d79f7d22ada3/pytest.xml`、`result.json`；临时数据库已停止且数据已清理。这是后端生产链路验证，本轮没有把原浏览器测试改为 native-3d 重跑。

本地 API 和 Worker 的共同运行配置可设为 `FEA_SOLVER_ALLOWLIST=["native-2d","native-3d"]`，不列入 pynite-3d；前端已有自动选引擎机制。需要保存/审阅并提交新的分析计划，已有冻结的 Pynite 计划不会因此自动换引擎。本次仅验证，没有修改个人运行环境或旧计划。

替换梁求解器不会自动补齐 J、纯 Area 的结果字段、Shell/MPC 的编译策略或动力工况请求；这些前端接线限制仍与上文相同。自有更高级能力位于独立的 native-shell-3d、native-connected-3d 等引擎，须按实际模型显式配置和另行验收。
