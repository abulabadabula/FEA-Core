R10 update (2026-11-05): [Cartesian mesh generation with explicit rectangular openings](native-cartesian-mesh.md) is a separate, stricter generation profile. It reuses these verified native kernels and requires frozen mesh approval/replay; it does not expand their formulations, physical DOFs or unsupported geometry. The historical kernel/geometry notes below remain intact.

# 自有 CST 膜与一般平面 Q4/MITC4

2026-11-05：当前R06前端面输入/压力与局部牵引/采样浏览契约见[面静力工作流](surface-static-workflow.md)，本轮状态与实际证据见[R06记录](../../plans/native-completion-2026-11-01/implementation-notes/R06.md)。下面保留原几何子阶段说明；R06不扩大Cartesian/匹配边/矩形Adini及物理DOF范围。

2026-10-29，M23 几何扩展，使用已有 `native-shell-3d`。
[原四种面行为](native-surface-behaviors.md) 和两个矩形 policy 保留。
选型见 [ADR 0013](adr/0013-native-planar-triangle-quadrilateral.md)。

## 显式范围

新 policy 为 `compiler.shell_policy="planar_surface_cartesian"`。

| 输入 behavior / 节点数 | 实际实现 | 节点局部 DOF | 输出标识与采样 |
| --- | --- | --- | --- |
| Membrane / 3 | 线性常应变 CST | u、v | shell3 / cst_membrane，1 个形心点 |
| Membrane / 4 | 等参 Q4，完整 2×2 积分 | u、v | shell4 / q4_membrane，4 点 |
| Shell-Thick / 4 | 等参 Q4 膜 + 协变剪切 MITC4 | u、v、w、rx、ry | shell4 / mindlin_mitc4，4 点 |
| Plate-Thin、Shell-Thin / 4 | 原 Adini 矩形薄板/薄壳 | 原 3/5 DOF | 原 formulation 和 9 点，仅矩形 |

三角形不提供弯曲刚度，不当作少一个节点的 quad。CST/Q4 膜可在同一模型共用
真实面内 DOF；与明确共节点的空间 EB 梁或已验完整壳组合时仍组装同一个系统。
不含完整壳的 Membrane+Plate-Thin 多行为组合仍无生产 capability rule。

生产面仍须平行 XY/XZ/YZ，允许面内旋转和正反法向。节点 0→1 定义局部 x，
与末边叉乘定义法向，y=n×x；局部轴为全局到局部的右手变换。
不自动重排输入顺序，不按全局 XY 的顺逆钟拒绝合法反向法向。
膜不激活法向平移/转角，厚壳只提供五个物理 DOF；不引入钻转罚刚度。

## 几何与数学

CST 使用自然坐标 `(r,s)` 下 `N=(1-r-s,r,s)`，形心 `(1/3,1/3)`，
权重 1/2 乘 signed detJ，物理积分量为三角形面积。

Q4 使用双线性几何映射。这里 `J=[[x,r,y,r],[x,s,y,s]]`，物理形函数梯度
由 `J*grad(N)=dN/d(r,s)` 求出。膜/曲率仍按原物理转角约定构造。
MITC4 在四个边中点采样自然协变剪切：
`gamma_r=w,r+x,r*ry-y,r*rx`，`gamma_s=w,s+x,s*ry-y,s*rx`。
分别沿对边方向插值后，在每个实际采样点用 `J*gamma_xy=gamma_rs` 变回物理
局部剪切。矩形的固定 a/b 剪切公式不能直接用于斜边四边形。

拒绝翘曲、任意斜面、凹/交叉/退化单元；四边形在四角和 Gauss 点检查有符号
Jacobian，不能取绝对值绕过负值。另有相邻边长比 1e4、相对 Jacobian 下限
`1e-8*max_edge²`、法向退化及冻结 length/Jacobian 容差限制。新 policy 下所有
面边都要求匹配顶点，边上悬挂节点明确拒绝；不自动细分、合并或建立 tie。

材料沿用均匀各向同性 E、显式 `-1<nu<0.49`、正厚度和 SI；Mindlin 剪切系数
5/6 固定于 formulation。原 Adini 的非协调性和矩形限制不因本扩展改变。

## 一致荷载与结果

法向压力正值仍沿负有序法向；向量牵引可显式 local/global，自重仍为 rho*t*g。
一般 Q4 必须积分 `N_i*traction*detJ`，不能等分 area/4。示例梯形面积 1.15，
单位压力的四个节点力幅值为 `.275,.3,.3,.275`；合力和合矩符合实际面积/形心。
CST 均匀牵引则各为 area/3。膜法向压力/自重依旧不适用，每个原始面荷载在
工况因子叠加前独立检查，即使与梁相连也不悄悄投影丢弃。

raw 的局部位移/动作长度为节点数×6（18 或24），与本实体节点数和 formulation
联合校验；实际物理 DOF 仍可少于六槽。结果分别保留 1/4/9 点编号、自然/实际
坐标、Jacobian 积分量、轴/法向、source/analysis ID 和 top/bottom。CST 点号只能
为0，Q4/MITC4 仍为0–3，旧二维 plane 元数据约束不放宽。

膜不发布弯矩/剪力；薄板不发布膜力。原膜力 N/m、弯矩 N·m/m、剪力 N/m、
上下表面 plane-stress 应力 Pa 语义保留。没有跨材料/单元默认平滑，也不把
形心或 Gauss 采样极值说成连续场的全局极值。

## 独立质量与生产

数值模块 `solvers/native/shell/isoparametric.py` 使用解线性映射实现梯度/剪切。
独立 `postprocessing/planar_surface_reference.py` 用显式形函数、边切向/中点
平均和闭式 2×2 逆映射重建，不调用数值内核算子、荷载或求解函数。
检查原 K/f、自由残差、给定位移、反力、六分量物理平衡、能量、动作、膜/弯/
剪和表面应力。三角/四边形混合结果按每个实体的拓扑校验。

服务和 Worker 都需允许 `native-shell-3d`，计划冻结新 compiler policy。
本轮 adapter/recovery 升为 native-surfaces/3，共享后处理源码 hash 更新；
旧计划按冻结 pin 处理，旧结果仍可读，历史验收清单不覆盖。
已有 mixed rule 的历史名称不授予几何能力：具体节点数、behavior、policy、
几何和荷载必须通过编译与适配器检查。默认 allowlist/reject 策略不改。

仍有 6000 DOF、2000 元素、32 声明工况、100000 观测点和原 Worker/行数预算。
未开放三角板壳弯曲、非矩形 Adini、翘曲/曲壳、任意斜面、空间 MPC/非匹配 tie、
派生包络、非线性、质量/动力或生产 Timoshenko，不宣称大型工程性能。

见 [算例](../examples/native-planar/README.md)、[实际验收记录](../implementation-notes/M23-planar.md)。
