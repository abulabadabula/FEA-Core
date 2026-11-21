# M07：确定性验证与分析输入编译

`preprocessing/validation.py`、`geometry.py`、`compiler.py` 是纯 Python/Pydantic 实现，不依赖数据库、HTTP、NumPy/SciPy 或任何求解器。输入是 M02 规范 SI 模型与明确设置，输出是有 revision/hash/版本的 ValidationReport、AnalysisModel 和反查映射。它们是分析输入，不是计算结果。

## 入口与实际路径

```python
request = CompileRequest(
    revision_id=revision_id, revision_hash=content_hash(model), settings=CompileSettings()
)
result = compile_model(model, request)
# result.model 仅在 result.report.compilation_ready 时存在。
```

原始 JSON 先通过 M02 load_canonical / M03 importer 的 schema、单位与引用检查。ModelValidator 对已构造的 CanonicalModel 继续做 reference/geometry/physical/capability 检查；CLI 的 schema 失败也返回 code/Pointer，不回显完整输入。

生产 HTTP 工厂将真实 ModelValidator 接到 M06 DeepValidator port，新增发布记录的 deep_validation=checked。发布仍可保存结构完整但几何/能力未通过的版本，analysis_ready 保持 false。历史发布证据不回写；直接手工构造 ModelService 的调用者应显式注入验证器，原 None port 保留兼容语义。

两个实际接口均要求身份与 model:read：

- POST `/api/v1/projects/{project_id}/revisions/{revision_id}/validation`，body 为 CompileSettings（默认设置发送 `{}`）。返回 200 的诊断报告，检查未通过时 compilation_ready=false。
- POST `/api/v1/projects/{project_id}/revisions/{revision_id}/compilation`，成功 200，返回 report/model 及 compiled hash ETag；失败 422、model=null 和定位 issues。请求设置本身非法也为 422，使用 FastAPI 标准 detail；两种 shape 均写入实际 OpenAPI。

RevisionPreprocessor 每次鉴权并通过同一个 Repository/UoW 读取指定 immutable revision、复核 hash，然后关闭数据库事务再做纯计算。没有读“最新草稿/最新库”，不持 SQL 锁运行几何检查，也不建立 job、运行 solver 或修改 revision。跨项目/租户、撤销成员与逻辑删除继续由 M05/M06 拒绝。

## 检查分层

| 层 | 已实现检查 |
| --- | --- |
| schema/reference | M02/M03 schema/单位/finite 输入；实体唯一与引用、section/element 匹配、支座/荷载引用、case/combination DAG 循环与缺引用 |
| geometry | 零长度、triangle/Q4 Jacobian 与方向、退化/折叠/凹四边形、重复节点/构件、成员相交和内部未连接节点提示 |
| physical/DOF | 相连元素激活 DOF、无效荷载方向、重复支座/给定位移、已有支座的非零值、G 或 E/nu、plane nu、自重密度/明确重力/有限范围 |
| kinematic | 每个连通分量的 3/6 个刚体运动约束秩，双端轴向/扭转释放奇异性；其余释放保留并提示求解器检查 |
| capability | 显式 shell/MPC/动态/质量/通用 polygon unsupported；禁止丢弃对象后继续编译 |

每项问题包括 code、stage、severity、Pointer 和适用的 entity_ids。Pointer 指向被检查的 canonical 模型或 `/settings/...`，不是旧 frontend JSON；原文追溯可结合 M03 mapping。发布时先规范排序再深层检查，保证冻结诊断 Pointer 对应实际持久化顺序。离线检查文件时，Pointer 对应输入 canonical 模型的顺序。

刚体秩检查不是刚度矩阵秩检查：使用平移/转动的解析运动行，对每个分量以自身坐标原点和长度归一化，再做最多 3/6 列消元，pivot tolerance=1e-10。能识别未约束刚体运动，不能证明结构没有内部机构、病态、锁死或数值失稳。因此 stability_checked=false，始终有 STIFFNESS_STABILITY_NOT_CHECKED 提示，analysis_ready=false。M08 的能力/计划与 M09/M10 的真实刚度/求解验收仍不可跳过。

## DOF、单元与映射

节点按 source ID 排序，激活顺序固定为 UX/UY/UZ/RX/RY/RZ 的适用子集。frame2d 使用 UX/UY/RZ，frame3d 使用全部六项，显式 XY plane-stress/plane-strain 的 3/4 节点只使用 UX/UY。共享 frame/plane 节点只共享平动索引，frame 所需 RZ 保留在该节点，不分配给相连 plane 单元。

未使用节点保留在 CompiledNode 中，dof_indices 为空并给出 UNUSED_NODE；不会生成零刚度自由度。声明在未激活 DOF 上的支座给出 INACTIVE_SUPPORT_DOF 提示，不创造刚度；施加非零荷载或非零给定位移则拒绝。真实可疑释放不会通过删 DOF 掩盖；local releases 随元素完整保留，静力凝聚留求解器实现。

EntityMap 把 source entity ID、analysis ID 与零基 solver_index 相连。DofEntry 可按 index 反查 source node/dof，free_indices/constrained_indices 只分组，不删减完整索引。analysis IDs 使用 `an:node:<index>` / `an:element:<index>`，不依赖截断长 source ID。节点、元素、材料、模式、荷载和 case 具有确定顺序。

plane3/plane4 只编译调用者显式提交的单元连接和属性。三角形使用仿射参考三角形的 detJ；Q4 检查四个角点、中心与 2×2 Gauss 位置。先平移到单元局部原点再计算 Jacobian/面积，避免大地坐标导致抵消误差。不会用渲染三角化生成 FE mesh；没有 B 矩阵、刚度、积分求解、patch test 或收敛能力声明，这些由 M20/M21 负责。

## 局部轴与荷载

frame local x 从 I 指向 J。2D local y=(-x_y,x_x,0)、z=(0,0,1)。3D 将明确 reference_axis 投影到垂直 x 的平面形成 y，再取 z=x×y；reference 默认全局 Y，近平行（|dot|≥1−1e-12）时使用最不平行的全局 X/Y/Z 轴，记录 LOCAL_AXIS_REFERENCE_FALLBACK。rotation 用 rad，绕 local x 的右手正转：y'=cosθ y+sinθ z，z'=−sinθ y+cosθ z。

local_axes 的三行把 global vector 转到 local。此规则属于 fea-compiler/1，不宣称与 Pynite 的默认轴相同；M10 adapter 必须显式映射与核验。节点力/矩按 global DOF 保存；global 杆均布力转为 local，local 杆力原样保留。编译不提前猜测等效节点力或释放恢复。

非零 self_weight_multiplier 必须有明确 gravity 和正密度。frame 生成 N/m 的 rho·A·gravity·factor，plane 生成 N/m³ 的 rho·gravity·factor，厚度仍在确切 section 中供后续积分。body force 不当 surface traction，不重复乘厚度，也不隐式增加 DEAD。已声明荷载和自重分别保留，不推测两者是否重复；全部生成量也受 max_loads 约束。

StaticCase 的 pattern factors、线性组合/包络的依赖与 factors 保留，Kahn 拓扑排序不使用递归。M02 引用规则兼容扩展为允许 combo 引用同模型的 case/combo；循环由 M07 拒绝编译。没有运行组合、包络或动态积分。声明了未支持动态输入的模型整体拒绝编译，不通过隐藏未选工况取得成功。

## 给定位移、hash 与兼容性

CompileSettings.prescribed_displacements 保存 node_id、dof 与 SI value（平动 m、转动 rad），只允许该 DOF 已在 canonical 支座中固定且被元素激活。重复定义拒绝；不把自由 DOF 偷改成支座。一个设置集合适用于这次编译，不代表按工况变化的沉降功能。

这样无需给旧 CanonicalModel 支座新增默认字段，旧 revision 的 canonical bytes/hash 不变。永久工程设置和运行授权应由后续 plan 冻结；仅保存 revision 而丢失这份设置不会自动重现沉降。相同模型、revision UUID 与设置得到相同映射、settings_hash 和 compiled_hash；不同设置/编译版本产生不同 artifact。compiled hash 对除自身字段外的 AnalysisModel 的确定 JSON 求 SHA-256，包含 canonical_snapshot、settings、revision/hash 和版本；不宣称几何相似就 hash 相同。

AnalysisModel/EntityMap 采用有默认值的兼容扩展，保留 M02 字段和导入路径。完整编译输出带 compiler_version=fea-compiler/1 与 hash；实例化旧最小 DTO 不表示已经编译或可执行。CompilerExtension port 与 PluginProvenance 为后续 mesh/MPC/mass 提供同一返回边界，当前没有安装这些插件、没有空实现或伪造 plugin evidence。

## 容差与资源边界

默认 length_tolerance=1e-9 m、jacobian_tolerance=1e-14 m²；设置可调并进入 hash，合法范围分别为 1e-15–1 m 和 1e-30–1e4 m²。reference vector 必须有限且模长≥1e-12；coordinate_limit 默认 1e12 m，可配置至 1e15。阈值是显式检查设置，不是单位换算或规范合格标准。

默认 max_nodes/max_elements=10000、max_cases=1000、max_loads=50000（包括生成自重）；请求可提高到契约中的有界上限。两类 topology scan 各有默认 100000 检查预算，用尽后明确提示 TOPOLOGY_CHECK_LIMIT，不宣称完成全部相交审查。每份报告仍不等于刚度稳定性/安全性认证；本模块没有任意规模性能承诺。

纯数值几何采用 CPython binary64 float；独立单位测试对方向余弦/矩形 Jacobian 使用 2e-15 的绝对/相对误差，整数坐标的 DOF/面积/荷载 fixture 则精确比较。没有放宽工程结果容差来获得通过，因为本模块不生成位移、内力或反力结果。

## 可重复离线示例

从 backend 目录：

```powershell
uv run --no-sync fea validate-model examples/canonical/cantilever.json
uv run --no-sync fea compile-model examples/canonical/cantilever.json --revision-id 00000000-0000-0000-0000-000000000007 --settings examples/analysis/cantilever-settlement.json
```

CLI 只检查 canonical SI 文档；frontend 文件先使用现有 import-model。离线 revision-id 是示例身份，不会因此创建数据库行。有效编译 exit 0；schema/几何/unsupported 等失败 exit 2 且不返回部分 AnalysisModel。

[手算映射 fixture](../examples/analysis/cantilever.expected.json)、[给定位移设置](../examples/analysis/cantilever-settlement.json) 和[实际编译输出](../examples/analysis/cantilever.compiled.json) 均为 synthetic。实际输出来自上述 CLI，不是求解结果。阶段测试、安装与未运行项见 M07 implementation note；参考 [TU Delft 等参映射](https://teachbooks.tudelft.nl/computational-modelling/introduction/isoparametric_mapping.html)、[Pynite releases](https://pynite.readthedocs.io/en/latest/member.html) 和[稳定性说明](https://pynite.readthedocs.io/en/latest/stability.html)，不把上游能力当成本项目实现。
