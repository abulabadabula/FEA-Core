# M09：native 2D 静力内核的数值约定

本文记录 M09 实施采用的公式、输入边界和原始结果语义；验收状态与实际测试证据另见 implementation-status 和模块实施记录。native 消费冻结的 AnalysisModel/AnalysisPlan，在本进程内使用 NumPy/SciPy 计算，不访问数据库。输出 RawResult；M11 的统一结果归一化、质量认证、包络和发布仍是后续模块。

## 范围与运行入口

首期范围是二维线弹性小位移静力：轴向 truss2d、Euler–Bernoulli frame2d、节点力与力矩、frame 的局部/全局均布荷载、明确密度与重力生成的自重、给定位移，以及 frame 的局部 RZ 端释放。纯桁架承受横向杆分布荷载时拒绝；桁架没有用来承受该荷载的弯曲刚度。frame/truss 混合模型仍由一个 native 系统共同组装和求解。

支持的工况为 linear_static 与相同线性系统下可证明相容的 linear_add。非零给定位移使系统对外荷载呈仿射关系：依赖展开后的静力基线系数总和必须为 1，否则明确拒绝，不能把重复沉降当荷载相加。默认求解所有工况时，存在 envelope 就拒绝而不是略过；低层显式选定静力工况可只求该依赖闭包，生产 adapter 仍按整个模型的声明特征匹配。envelope、三维、面单元、MPC、动力与非线性请求明确拒绝。

离线入口采用：

```text
fea solve-model SOURCE --request REQUEST --revision-id UUID
```

SOURCE 是规范 SI 模型文件，REQUEST 是 PlanInput；请求中的版本、编译设置、求解选项和预算先被冻结并校验。成功输出 RawResult JSON，`native_data` 保留稀疏矩阵、荷载、边界、映射与构件采样数组；这不是已经通过统一质量认证的 ResultBundle。具体字段以生成的 JSON Schema 为准。此入口不创建持久 job，不写数据库，也不发布共享结果。

默认部署没有启用任何引擎。API 可配置 `FEA_SOLVER_ALLOWLIST=["native-2d"]`；CLI solve-model 是显式选择本地 native 运算。注册时核验 fea-backend 的实际安装版本、NumPy/SciPy 精确 pins、14 个解析观测及实际源码 hash；依赖缺失会排除。capabilities 的 raw 阶段与 null 共享 postprocessor 公开可见。

默认 condition_limit=1e12、residual_tolerance=1e-8、member_stations=11，全部解析进计划。条件阈值只允许 1e4..1e12，残差阈值只允许 1e-14..1e-8，站点数为 2..101；未知选项、布尔站点数和越界值拒绝。最多 50,000 DOF、32 个批次工况、50,000 patterns、10,000 case 定义及 500,000 次稀疏系数展开工作；adapter 对整个模型最多 32 个声明工况。数值上限是保护边界，不是速度或内存保证。prepare 只做已知数组/采样存储下界检查；wall-time、完整 RSS、BLAS 线程和取消必须由 M14 独立进程实施。

## 局部轴、自由度与单位

节点 I→J 为局部正 x。令 `c=(Xj-Xi)/L`、`s=(Yj-Yi)/L`，局部正 y 的全局分量为 `(-s,c)`，正 z 垂直 XY 平面向外。平动从全局转到局部的矩阵是：

```text
R = [[ c, s],
     [-s, c]]
```

RZ 为绕正 z 的逆时针转动，记作 θ，且 θ=v′。truss 的单元全局顺序为 `[UXi,UYi,UXj,UYj]`；frame 为 `[UXi,UYi,RZi,UXj,UYj,RZj]`。frame 局部顺序相应为 `[ui,vi,θi,uj,vj,θj]`。T 将全局单元位移转为局部位移，`kg=Tᵀ kl T`，`pg=Tᵀ pl`。RZ 在平面正交旋转下保持同一正号。

内部长度 m、力 N、弯矩 N·m、弹性模量 Pa、转角 rad。均布力的单位是 N/m，轴向刚度 EA 单位 N，弯曲刚度 EI 单位 N·m²。原始节点顺序、单元映射和激活 DOF 都由编译器固定；未激活 DOF 不能作为算出的零值报告。

## 单元刚度与一致等效荷载

轴杆局部轴向刚度为 `(EA/L)[[1,-1],[-1,1]]`。其全局刚度亦可写成 `(EA/L)bᵀb`，其中 `b=[-c,-s,c,s]`。

frame 在位置 `[0,3]` 放入轴杆矩阵，在位置 `[1,2,4,5]` 放入以下弯曲矩阵：

```text
EI/L³ * [[ 12,   6L, -12,   6L],
         [ 6L,  4L², -6L,  2L²],
         [-12,  -6L,  12,  -6L],
         [ 6L,  2L², -6L,  4L²]]
```

局部均布荷载 `(qx,qy)` 的一致节点向量按同一 frame 顺序为：

```text
p = [qx L/2, qy L/2, qy L²/12, qx L/2, qy L/2, -qy L²/12]
```

全局均布荷载先用 R 变换；编译器生成的自重遵循相同路径，只计一次。这里的 p 是加入全局荷载向量的外荷载；构件端作用力采用 `e=kl dl-p`，不能把 p 的正号直接当作固定端作用力的正号。

桁架横向分布荷载不按相对阈值删掉：显式 local qy 即使很小也拒绝。新增 truss 编译仅当源全局荷载与实际端点向量的二进制浮点叉积精确为零、源 z 也为零时，确认纯轴向并消除坐标旋转产生的 qy/qz 舍入；自重同理。不能证明平行的输入保留原投影，交由严格能力检查拒绝。旧 frame 的编译数据和 hash 不变。

## 释放、边界条件与组装

首期端释放只接受 frame 的 RZ，其他释放不能通过减小刚度来近似。把完整局部单元分为保留自由度 a 与释放的内部自由度 r，释放端合力为零时：

```text
k̄ = kaa - kar solve(krr, kra)
p̄ = pa  - kar solve(krr, pr)
dr = solve(krr, pr - kra da)
```

凝聚同时作用于刚度与等效荷载，求解后用原始矩阵和恢复的 dr 计算端力、采样与释放端力矩检查。若 krr 奇异，或释放造成整体机构，必须失败。完全释放连接处仍存在的自由节点 RZ 若没有任何刚度，也会失败；物理上无意义的节点转角可由用户显式给定零值作为 gauge，该操作不意味着把释放重新固接。

全局矩阵用 COO 三元组组装，重复条目相加后转 CSR/CSC。保留未经边界修改的 K 和外荷载 f。对自由 DOF f 与给定 DOF c：

```text
Kff df = ff - Kfc dc
reaction = K d - f
```

反力只在对应约束 DOF 解释为支座反力；自由 DOF 上的剩余量是平衡残差。没有显式矩阵求逆，也不默认把整体矩阵转 dense。相同 K 与边界分区的一个求解批次内，多 RHS 复用一次 LU 分解；不建立跨请求分解缓存，输入改变后重新组装和分解。

## 构件场恢复与采样

构件站点以 `ξ∈[0,1]` 表示，物理位置 `x=ξL`。端力按 I→J 的两个端部、各自局部正方向定义。截面轴力 N 以拉为正，弯矩 M 以正曲率/下缘受拉的 sagging 为正，剪力 V 采用 `V=M′`：

```text
N(x) = -e[0] - qx x
V(x) =  e[1] + qy x
M(x) = -e[2] + e[1] x + qy x²/2
```

例如向下均布荷载的简支梁给出跨中正弯矩；向下端力的悬臂给出根部负弯矩。端部节点作用力与截面力有符号差异，不能共用一个没有说明的“端力”数组。

轴向位移使用 `u=(1-ξ)ui+ξuj+qx x(L-x)/(2EA)`。弯曲位移包含 Hermite 场与分布荷载的精确 bubble：

```text
H = [1-3ξ²+2ξ³, L(ξ-2ξ²+ξ³), 3ξ²-2ξ³, L(-ξ²+ξ³)]
v(x) = H·[vi,θi,vj,θj] + qy x²(L-x)²/(24EI)
θ(x) = dv/dx
```

使用恢复后的释放转角。bubble 的两端位移和转角均为零，但跨内通常不为零；因此固定两端均布梁不能输出一条零挠度线，简支梁也不能仅插值两个为零的端位移。以上闭式恢复适用于本模块的常截面、常 EI 与均布荷载子集。

## 数值诊断与结果阶段

自由刚度经 Jacobi 对角缩放后用稀疏 LU 求解。奇异分解、无刚度自由 DOF、非有限输入/输出、无效几何、非法释放和明显残差失败均产生明确诊断，不能生成“合格零结果”。基于逆算子和 `onenormest` 的条件数只是启发式估计；该函数估计的是 1 范数下界，因此小估计值或小残差不能证明没有机构。

力与力矩残差采用相应参考尺度，不能直接把不同量纲混为一个向量范数。诊断需保留原 K/f、边界、端力与全局平衡检查所需数据。`dᵀKd/2` 是相应离散系统的能量量，不自动等于包含均布荷载 bubble 的完整恢复场应变能；非零给定位移下的外功还包含支座做功。能量比较必须说明适用条件。

生产注册只能暴露已通过数值验证的能力组合。原生恢复版本为 `native-recovery/1`；原始计划的 `result_stage=raw`，共享 `postprocessor_version=null`。这是可计算的原始数值能力，不能表示 M11 已存在。调用统一归一化/质量认证应返回稳定的 `POSTPROCESSOR_UNAVAILABLE`；不得构造 `quality=passed` 以绕过 M11。M11、任务执行隔离与持久结果发布完成前，不把此离线能力描述为完整生产求解闭环。

## 公式来源与依赖

公式按上述 XY、θ=v′ 约定独立推导与实现。Delft University of Technology 的 [轴杆关系](https://oit.tudelft.nl/CIEM5000/2026/lecture1/single_element.html)、[Euler–Bernoulli 刚度](https://oit.tudelft.nl/CIEM5000/2026/lecture1/other_elements.html)、[一致荷载](https://oit.tudelft.nl/CIEM5000/2026/lecture2/element_loads.html) 与 [微分方程](https://oit.tudelft.nl/CIEM5000/2026/lecture1/recap.html) 提供推导依据。该课程使用 XZ 平面和 φ=−w′，其印刷矩阵的转动耦合项/荷载力矩正号不能直接复制到本文。本文的 bubble 由 `EA u″=−qx`、`EI v⁗=qy` 及两端齐次条件积分得到；截面力由端部平衡恢复。

[MFEM 的静力凝聚说明](https://docs.mfem.org/3.3/classmfem_1_1StaticCondensation.html) 给出 Schur 补、右端修正和内部自由度恢复的通用关系。[Delft 非零 Dirichlet 说明](https://oit.tudelft.nl/CIEM5000/2026/lecture2/direchlet.html) 给出给定位移的分块消元关系；代码中使用线性求解，不显式求逆。

本阶段依赖固定为 [NumPy 2.5.4](https://pypi.org/project/numpy/2.5.4/) 与 [SciPy 1.18.1](https://pypi.org/project/scipy/1.18.1/)。两者均提供 CPython 3.12 Windows x64 wheel；[SciPy 1.18.1 的官方项目配置](https://raw.githubusercontent.com/scipy/scipy/v1.18.1/pyproject.toml) 要求 Python≥3.12、NumPy≥2.0.0 且 <2.8，与此固定组合相容。采用 [COO](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.coo_array.html)、[splu](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.splu.html) 与 [onenormest](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.onenormest.html) 官方接口。

NumPy 与 SciPy 的顶层源码均使用 BSD-3-Clause，分别见 [NumPy LICENSE](https://raw.githubusercontent.com/numpy/numpy/v2.5.4/LICENSE.txt) 和 [SciPy LICENSE](https://raw.githubusercontent.com/scipy/scipy/v1.18.1/LICENSE.txt)。分发时保留其版权、许可和免责声明，以及已安装 wheel 中依赖库的额外许可文件；顶层许可不替代 wheel 所含全部第三方声明。
