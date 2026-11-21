# M22 线性刚体 Body：离线子阶段

本文件记录独立离线接口及当时验收；后续Body二维生产接入见[生产文档](body-production.md)，历史离线回执保留原实现pin。

Body使用显式参考节点、原全局活动DOF和小转角刚体运动。现阶段可编译2D frame/truss模型中的框架Body组以及3D frame Body组；**实际离线静力求解仅2D**。3D编译、仿射变换、支座/约束作用恢复和质量同余接口可用，但不是3D Body求解验收。Body生产plan/Worker、Pynite Body、plane/shell/solid连接、重叠组和约束种类混用仍关闭。用户自有3D/M24继续延期，3D计算内核仍PyniteFEA3.2.0，engine字节不变。

## 运动学和契约

Constraint增加可选 `body: {"reference_node_id":"r", "kinematics":"linearized_rigid_body"}`，仅kind=Body可用。旧无body元数据的JSON仍可读，默认策略仍拒绝MPC；显式编译策略 `body_rigid_offline` 要求完整定义。参考节点必须在node_ids中且有实际连接单元激活的DOF。

对原位置差d=x_s-x_r，约束为：

```
u_s = u_r + theta_r × d
theta_s = theta_r
ux_s = ux_r + ry_r*dz - rz_r*dy
uy_s = uy_r + rz_r*dx - rx_r*dz
uz_s = uz_r + rx_r*dy - ry_r*dx
```

这是线性化小转角关系，不是有限旋转。坐标和位移为m，转角rad；右手系，原global轴，约束作用对结构为Cᵀλ。二维使用UX/UY/RZ，三维使用UX/UY/UZ/RX/RY/RZ，声明dofs必须恰含这些分量。Body锁定从节点已有转角；XY diaphragm从节点转角独立，两者不能替换。全局Body转角与梁局部释放端的内部转角也不同。

每个组节点互不重叠，每节点均需完整原活动刚体DOF；不会给纯桁架/continuum添加虚拟转角。二维源可以含桁架，但Body节点必须具有框架激活的UX/UY/RZ，组外原桁架DOF保持独立。重合框架节点可以形成零偏心刚接，仍保留独立源ID，不隐式合并或删除构件；真实微小偏心不被snap为零。

BodyReduction记录dimension、原DOF行、稀疏T、非零u0、原代表索引、带几何系数的独立方程、参考位置及各组原物理支座。2D/3D组分别有3/6个刚体广义坐标；按max(1m,组最大坐标差)缩放转角，小支座系统逐行归一化。SVD相对阈值1e-12判秩，QR选主元并用solve形成仿射自由基，不求逆。物理支座重复/冲突、重复/重叠/循环组、失活DOF与预算超限明确拒绝，不粗暴丢方程。

编译器只产生映射和mpc plugin hash；数值层一次执行 `u=Tq+u0`、`Kr=TᵀKT`、`fr=Tᵀ(f-Ku0)`。原支座行精确给定，原自由/约束DOF映射仍可查询；compilation_ready不等于稳定性或analysis_ready，实际变换K负责机构/病态诊断。全给定系统q维数为零且无需LU；多工况共用一次LU，不加弱弹簧、penalty或自动支座。

## 求解、检查与作用恢复

2D Body复用既有原K/f组装、释放凝聚、缩放稀疏LU和原构件恢复。`BodySolveResult` stage=offline_body_raw，quality_certified=false/publication_ready=false。私有数学raw包括原/约化K、原位移、实际支座反力、约束力/力矩、λ及完整原构件结果；不是标准生产ResultBundle。

各组用原几何刚体B将残差映射到广义力/力矩，再解独立支座Aᵀ方程恢复实际物理反力。每条独立从节点方程λ为其原DOF残差减去该DOF支座反力，按源运动学分配Cᵀλ。平移方程乘子为N，转角方程为N·m；参考点约束力矩含偏心力臂与从节点直接力矩。组外原支座沿用原系统反力。

独立检查器从源坐标另建C，核对CT=0、Cu0=0、自由基维数、原支座行、原/约化刚度、物理荷载、原位移、Cᵀλ、虚功和整体/约束自平衡。平移兼容用m容差，转角兼容用rad容差；原构件K/f由三点EB/轴向积分及释放消元独立构造，复用共享M11原系统/能量/成员恢复检查。错误metadata、映射或实现pin直接拒绝；篡改向量/矩阵和成员场不能成为passed结果。

`transform_square(matrix,reduction)` 对原稀疏方阵作TᵀMT或TᵀKT；空间接口保留转动惯量、平动/转动耦合及平行轴项。非零u0用于静力右端，不加进线性质量同余。此接口不是质量源组装、模态或3D结构求解。

## CLI与预算

```powershell
.venv-m20-installed/Scripts/fea.exe body-capabilities
.venv-m20-installed/Scripts/fea.exe body-solve examples/body/eccentric.request.json
.venv-m20-installed/Scripts/fea.exe body-check examples/body/eccentric.request.json --result examples/body/eccentric.raw.json
.venv-m20-installed/Scripts/fea.exe compile-model examples/body/spatial-free.model.json --settings examples/body/spatial-free.settings.json --revision-id 00000000-0000-0000-0000-0000000008ac
.venv/Scripts/python.exe scripts/replay_body.py --python .venv-m20-installed/Scripts/python.exe
```

请求10MiB、raw64MiB、检查policy1MiB，严格JSON拒绝重复键/非有限值。50000原DOF、32个已声明基本工况、100000构件采样、1000000保守质量工作量；编译受topology_check_budget控制。未支持组合/包络、动态荷载/质量源及3D Body solve明确失败。API编译使用既有鉴权接口；即使显式编译成功，也不能冻结未验证生产Body计划或创建任务/结果。

安装CLI示例、真实API门控和最终回执见[实施note](../implementation-notes/M22-body.md)。离线CLI不声称经过Worker Windows Job Object隔离。历史Equal/楼板回执保留原源码pin；源码更新后旧raw须按其原实现重放，不能把旧快照当成新实现运行结果。
