# 自有三维矩形膜、薄板与薄壳

2026-11-05：当前前后端输入与真实结果采样浏览见[R06面工作流](surface-static-workflow.md)与[本轮记录](../../plans/native-completion-2026-11-01/implementation-notes/R06.md)。新source压力/局部牵引只是既有规范荷载的边界接线；不改变下面的单元理论/荷载运动空间，也不意味着Windows长期或Linux运行验收通过。

同日后续：新 `planar_surface_cartesian` policy 开放三角膜与一般凸平面 Q4 膜/
MITC4 厚壳，见[几何扩展契约](native-planar-surfaces.md)。本文保留矩形子阶段
及旧 policy 范围；Adini 仍矩形，其他未验项不因此开放。

2026-10-29，M23 继续：在 `native-shell-3d` 内加入三个真实 formulation。
原 [MITC4/Shell-Thick](native-shell-3d.md) 保留；二维 CST/Q4 plane stress/strain
及 `native-3d` 空间 EB 数学代码不改。选型见 [ADR 0012](adr/0012-native-rectangular-surface-behaviors.md)。

## 行为与有效自由度

| 输入 behavior/formulation | 实际内核 | 每节点局部物理自由度 | 结果 formulation |
| --- | --- | --- | --- |
| Membrane | 全积分双线性 plane-stress Q4 | u、v | q4_membrane |
| Plate-Thin | 非协调 Kirchhoff–Adini 矩形 | w、rx、ry | kirchhoff_adini |
| Shell-Thin | 上述 Q4 膜 + Adini 弯曲 | u、v、w、rx、ry | q4_adini |
| Shell-Thick | 原 Q4 膜 + MITC4 Mindlin | u、v、w、rx、ry | mindlin_mitc4 |

沿用有序矩形、全局到局部右手轴、均匀正厚度、SI、显式 E 和 `-1<nu<0.49`。
生产面仍与 XY/XZ/YZ 平行，允许面内转动和反向法向。每节点的全局 DOF 来自
相应物理运动空间；共节点取真实并集。纯 XY 膜的 UZ/RX/RY/RZ 不激活，纯 XY
薄板的 UX/UY/RZ 不激活。结果用 null/availability=false 保留缺失分量。
钻转刚度严格为零，梁参与不意味着膜能传递独立节点弯矩。

显式启用 `compiler.shell_policy="rectangular_surface_cartesian"` 才能使用三个新行为。
旧 `mitc4_rectangular_cartesian` 继续只允许 Shell-Thick；默认 reject，旧默认 JSON
字节不增加字段。三种行为各自有 capability rule，不能从相同的四节点外观推断等价。

## 薄板数学与积分

Adini 标量挠度空间为 `P3 + span(x³y,xy³)`，在四角插值 w、w,x、w,y，共十二参数。
物理转角约定是 `rx=w,y`、`ry=-w,x`，曲率为 `(-w,xx,-w,yy,-2w,xy)`。
本构弯曲矩阵 `B=t³*D/12`，膜矩阵 `A=t*D`。薄板没有独立横向剪切应变、剪切
刚度或人为罚参数；因此不包含厚板的剪切柔度。薄壳是平面同质板的膜/弯曲组合，
不代表一般曲壳或偏心层合板。

数值内核从角点条件求解十二阶多项式插值矩阵，用完整 3×3 Gauss 积分弯曲刚度
和一致面荷载。独立后处理由显式角点形函数及其导数重新积分，不调用该插值求解
或数值内核的刚度/荷载/恢复函数。薄板/薄壳输出九个实际积分点，原膜/MITC4
输出四点；point_index、自然/全局坐标、积分权重、法向和 formulation 均冻结校验。

Adini 的挠度沿匹配矩形边连续，斜率仅在角点共享，不声称 C1 协调或 BFS。
本子阶段拒绝薄单元边上的悬挂节点，不建立自动 tie、不合并不同 ID 节点。
规则矩形网格的实际 Navier 收敛验证不能推广成非匹配/畸变网格认证。

## 荷载与输出

膜只接受面内面牵引和面内重力；未预张拉线性膜不承受法向压力或横向自重。
纯薄板只接受法向面牵引/压力/重力；切向荷载必须由实际膜/梁等提供相应刚度。
即使同节点接了梁，不符合 behavior 的面分布荷载也会报 `SURFACE_LOAD_UNSUPPORTED`。
节点荷载则按该节点实际 DOF 并集解释。每个原始分布荷载独立检查，不能用工况
抵消或零系数掩盖不适用荷载。

薄板的横向一致荷载含角点力和角点矩，由 w 的插值积分得到，不能直接沿用
MITC4 每节点 area/4 力而遗漏力矩。normal pressure 正值仍沿负有序法向，
自重仍为 rho*t*g；二维 body force 的 N/m³ 语义不变。

膜仅发布 `shell_membrane_force` 和 `shell_surface_stress`；不发布虚假弯矩/剪力。
薄板仅发布弯矩、剪力、表面应力；不发布虚假膜力。薄壳发布全部上述字段。
上下表面应力为 `N/t ± 6M/t²`，膜的两面值相同，仍保留真实表面身份。

薄板剪力由 `Qx=Mxx,x+Mxy,y`、`Qy=Mxy,x+Myy,y` 恢复，是单元多项式的平衡
派生量，非剪切本构值或逐点满足外部分布荷载的保证。无跨单元平滑，不将有限
Gauss 采样极值说成连续场全局极值。原 MITC4 剪力仍由 S*gamma 恢复。

## 生产接入与边界

服务和 Worker 的 allowlist 都需加入 `native-shell-3d`。每种新行为可独立使用或
与明确共节点的空间 EB 梁统一求解；含 Shell-Thin/Shell-Thick 的已验混合面模型
保留每个实体自身 formulation。不含任一完整壳的 Membrane+Plate-Thin 组合
尚无生产 capability rule，计划明确拒绝，不能由内核能组装推断已经发布。

继续使用原冻结 revision/plan、实际隔离子进程、独立数值质量、权限、原子发布、
结果查询和分页。引擎/恢复版本升级为 native-surfaces/2，后处理源码 hash 更新，
历史计划必须按冻结版本检查，不能改标签继续执行。旧回执是历史证据，不覆盖。

限制仍为 6000 DOF/2000 元素/32 声明工况/100000 观测点和原 Worker 预算。
三角形、一般/翘曲四边形、任意斜面、空间 MPC、非匹配连接、派生包络、非线性、
质量/模态/动力及生产 Timoshenko 不在本子阶段开放范围。

运行命令见 [新算例](../examples/native-surfaces/README.md)，执行证据与当前状态见
[M23 后续说明](../implementation-notes/M23-surfaces.md)。
