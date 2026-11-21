# 自有三维梁内核（M24 首期）

当前补充（2026-11-04）：R03/R04 已接通可靠截面与显式 Timoshenko/策略，R05 补原生梁前端全链路、重力/沉降/组合和取消发布保护。当前输入与生命周期语义见 [R05 工作流](frame-static-workflow.md)、[截面](section-inputs.md)和[能力/计划](static-plan-contracts.md)。下文保留 M24 首期的历史范围说明；其中“仅底层 Timoshenko/前端未接线”和供应商对照描述不代表当前状态。当前仅 native-only，Pynite 接口/历史数据保留但不加载、不注册或测试；FEMaster 不接入。Windows 长会话可靠性仍属 R02 未决范围。

`native-3d` 实现自有空间 Euler–Bernoulli 线弹性静力求解，替代新计划中
`pynite-3d` 的空间梁静力子集。它不导入 Pynite、不调用旧 Flask/数据库，
不改变二维内核、既有 Pynite 实现或前端。服务和 Worker 的 allowlist 均需显式
包含 `native-3d`；默认空 allowlist 保持不变。Python 3.12、NumPy 2.5.4、
SciPy 1.18.1 与现有锁一致，没有增加依赖。

## 原代码迁移

已逐文件读取 `src/selfcode` 的 Python 源码并检查 AST/依赖；新生产代码位于
`src/fea_backend/solvers/native/frame3d/`。原 `selfcode` 文件保留。

| 原实现 | 本次复用与修正 |
| --- | --- |
| `beam_element_new.py` 的 12×12 轴向/双轴弯曲/扭转矩阵 | 提取为无状态 SI 单元函数，固定六 DOF 次序，用独立应变能积分和解析题核验 |
| `beam_element.py` / `beam_element_tim.py` 的剪切参数矩阵 | 保留显式 Timoshenko 单元刚度；修正 `Iy` 应配局部 z 向 `Az`、`Iz` 应配局部 y 向 `Ay`，不默认猜 5/6 |
| 原变换/荷载/内力流程 | 统一使用现编译器的右手轴行矩阵与工况映射，不混用 `R` 与 `R.T` |
| `matrix_assembler.py` / `linear.py` | 沿用分区消元思想，改为 COO/CSR 与现有缩放稀疏 LU，多 RHS 共一次分解；单元失败立即失败 |
| 原模型/服务器/结果管理 | 复用现有 immutable revision、plan、SolverAdapter 和共享后处理，不迁移旧服务或可变缓存 |

旧代码盘点还发现 `result_visualizer.py:236` 有未闭合括号、旧模块 import 路径和
`DofIndexer` 构造调用不一致、`Model` 元素 key 不统一、组装失败被捕获后继续、
旧单元荷载转置及工况筛选不一致。这些旧文件不进入新 wheel 或求解路径，
本次不对旧 Web/文件/数据库逻辑作修补。

## 数学与结果约定

- 内部 SI：N、m、kg、s、rad、Pa。每端 `(UX,UY,UZ,RX,RY,RZ)`，I 端在前。
- `local_axes` 三行是 global→local；`x` 从 I 指向 J，`y/z` 使用既有编译器的
  参考向量投影、近平行备用轴和绕 x 右手 roll。截面 `Iy` 对应 z 向挠曲，
  `Iz` 对应 y 向挠曲；扭转为 `GJ/L` 的 Saint-Venant 假设。
- 轴向 `EA/L`；弯曲为精确两节点 EB 矩阵；全跨均布力采用一致节点力。
  自重仅使用编译后的显式荷载，不重复乘重力或密度。
- 局部 RX/RY/RZ 释放对 `K` 和每个工况的 `f` 同时静力凝聚，随后恢复内部转角。
  双端铰弯曲、单端扭转释放的零刚度使用精确 Schur 恒等式；不人为增加支座或弱弹簧。
  joint rotation 与 released internal rotation 分离；真实机构由实际自由刚度分解拒绝。
- 支座分区右端为 `f_f-K_fc*u_c`，反力为 `K*u-f`。全给定模型允许零次 LU。
  非零沉降的线性组合只允许展开后的边界基线系数和为 1；不把沉降随荷载重复放大。
- 杆场以 Hermite 位移加均布荷载四次特解恢复，避免仅在节点间线性插值。
  内力为正 x 截面的 traction：`F=-a_i-q*x`，
  `M=-m_i+[x,0,0]×(a_i+q*x/2)`。raw 使用
  `native-positive-x-cut/1`；共享后处理直接消费这些符号。
- `SpatialRawData` 增量接受 engine/schema/sign 的严格对应组合；Pynite 默认值和
  旧 JSON 序列化不变。native raw 不伪装成 Pynite raw。normalized Bundle/查询协议沿用现有契约。

## 冻结、拓扑和质量

新引擎版本为实际 `fea-backend` 安装版本，adapter/recovery/schema 单独标识。
启动门控执行 22 项独立解析观测，再实际通过 adapter→raw→共享质量/Bundle，
证据散列绑定真实单元、内核、adapter、公共数值依赖及后处理实现。失败不发布能力。
每次执行仍核对冻结模型/plan/settings/receipt，并使用原 Worker 的资源、取消、lease、
fencing 和最终权限/原子发布规则；不增加 HTTP 同步求解入口。

物理杆内部已有节点默认报 `PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN`。
仅当冻结 `split_at_existing_nodes=true` 才在这些明确节点处拆分，沿用源杆截面、
荷载和局部轴，仅原两端保留释放，记录 child/source/station 映射。不自动合并
不同 ID 重合节点、不生成交点；同一站点多个候选拒绝。

上限为 6000 活动 DOF、32 个声明工况、10000 个 child、100000 次拓扑候选可由
现编译器预算进一步收紧；内核额外限制 nodes×elements≤1000000、成员采样≤100000。
每杆采样 2–101，默认 11。已知数组/COO/recovery/采样预算预检后仍受 Worker
实际内存和 64 MiB 默认输出限制。条件估计/残差门限沿用既有数值规则。

共享处理继续检查原工况向量、物理荷载平衡、给定位移、离散能量、源/child 映射、
释放与独立杆场，并生成组合、逐分量包络、mask、控制站点和来源。增加符号转换
使共享后处理源码 pin 更新；历史 plan 不会静默改用新实现，旧 pin 不可用时应创建新 plan。

## 明确范围

本次对外开放：恒截面、各向同性、空间 EB 梁、六向节点力/矩、全跨局部/全局均布力、
自重、全局固定/非零给定位移、转动端释放、多静力工况及适用线性组合/包络。

Timoshenko **仅有显式 `(Ay,Az)` 的底层单元刚度与独立短深梁/长细极限测试**，
未加入 canonical section/formulation、生产 capability、荷载场/质量归一化。
缺剪切参数不能猜补，也不会把 EB 模型默认切为 Timoshenko。M24 因而仍为 PARTIAL。
下一步需为其独立扩展截面契约、冻结 formulation、剪切一致荷载与场恢复/质量。

空间 MPC、壳/实体、点载直接落在杆内、分段/线性变化杆荷载、翘曲、剪心偏置、
非对称截面耦合、动力/质量矩阵、二阶与材料非线性保持关闭。旧 selfcode 的模态/谱/壳
函数不因为存在而视为可用。Windows 本地验证不代表 Linux、目标云或大型工程验收。

## 启用

新服务/Worker 配置 `FEA_SOLVER_ALLOWLIST=["native-2d","native-3d"]`，
规划时指定 `solver.allowed_engines=["native-3d"]`。旧 Pynite 版本/plan/result 不改写，
Pynite 可作为可选独立对照保留。可运行命令见 [算例](../examples/native3d/README.md)。
未修改前端生成类型；公共 HTTP 模型是向后兼容扩展，后端生成 schema/OpenAPI 已同步。
若后续前端要显式声明新的 raw schema 字面量，再在该范围内生成其类型。
