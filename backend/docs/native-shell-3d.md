# 自有 MITC4 三维壳与梁壳静力

2026-10-29 后续：本文记录原 MITC4 子阶段。Membrane/Plate-Thin/Shell-Thin
已由新显式 policy 下的独立 formulation 实现，见
[其他面单元契约](native-surface-behaviors.md)，下文未开放清单对这些新行为为历史范围。
旧 MITC4 policy、原四点结果和数学约定保留，不改为全部 behavior 的统一别名。

本阶段新增 `native-shell-3d`：恒厚、各向同性、平面矩形 MITC4 壳和空间 EB 梁
共用一个稀疏线性系统。`native-3d` 的原空间梁算法保留。原 `selfcode` 文件
不改写；旧壳的矩阵分解思路用于迁移，新剪切插值/坐标和恢复通过独立验证。
公式选型与来源见 [ADR 0011](adr/0011-native-mitc4-cartesian-shells.md)。

## 输入与物理假设

- canonical `Surface` 使用 `formulation="Shell-Thick"`，对应 surface section 的
  `behavior="Shell-Thick"`、正厚度 m、E Pa、显式 `-1<nu<0.49`。固定均匀厚度
  各向同性 Mindlin 剪切系数 5/6，明确记录在本 formulation 版本中。
- 4 节点顺序必须沿矩形边界，节点 0→1 定义局部 x，0→3 定义局部 y，
  `n=x×y` 定义局部法向。前三行轴矩阵将全局向量转为局部向量，不自动重排节点。
- 生产范围为与全局 XY、XZ、YZ 平行的矩形。允许同一坐标面内旋转矩形和
  正反法向；任意斜面需要另行实现旋转自由度基及支座映射，不由此子集推断可用。
- 明确编译选项 `shell_policy="mitc4_rectangular_cartesian"`；默认仍 reject，
  新字段在默认值下不写入旧编译设置。二维 plane stress/strain 的含义和行为不变。
- 内部每节点六槽 `(UX,UY,UZ,RX,RY,RZ)`；每个壳只提供三个平移和两个切向
  转角，法向钻转槽的单元刚度严格为零。编译器不为单独平壳分配该钻转 DOF。
  在 XY 平壳中 RZ 结果为 null/availability=false，而不是计算为零。

## 单元与求解

位移场为 `u(z)=u0+z*ry`、`v(z)=v0-z*rx`、`w(z)=w0`。膜应变为
`(u,x,v,y,u,y+v,x)`；曲率为 `(ry,x,-rx,y,ry,y-rx,x)`；横向剪切为
`(w,x+ry,w,y-rx)`。膜、弯曲、剪切刚度分别使用 `t*D`、`t^3*D/12` 和
`(5/6)*G*t*I`。MITC4 将两个自然坐标剪切分量在四个边中点取值后沿对边方向
插值，再在四个 Gauss 点积分，避免直接双线性剪切导致的薄板剪切锁死。

全局使用 float64 COO/CSR、Jacobi 缩放和共享稀疏 LU；多 RHS 一次分解，支座
消元右端为 `f_f-K_fc*u_c`。全给定模型允许不分解。无支座、钻转机构、过大条件
估计、非有限值或残差失败均明确拒绝，不通过改支座、弱弹簧或丢弃自由度修补。

梁和壳在明确共节点处共享其实际重叠 DOF。框架所需的第六转角仍属于框架；壳
不提供钻转刚度。该连接是有限元节点连接，不声称沿整条边有额外连续约束。
不同 ID 的重合节点不合并、非匹配网格/悬挂节点不自动绑定。若一个物理梁中有
既有节点，仍需冻结 `split_at_existing_nodes=true`，且分裂节点必须是明确激活了
六 DOF 的框架节点；不将仅有五 DOF 的壳节点偷偷变成梁节点。

## 荷载

| 输入 | 物理量与方向 |
| --- | --- |
| `surface_traction` | Pa/N·m⁻² 向量，显式 global 或 local；一致荷载为每节点 `traction*area/4` |
| `normal_pressure` | `pressure` 为有符号 Pa，正值沿负局部法向压入；仅 local，可与向量牵引区分 |
| 壳自重 | kg/m³ 质量密度 × 厚度 m × 明确重力 m/s² × 模式倍率，形成全局面牵引 |
| 节点荷载 | 全局力 N、矩 N·m；加载于未激活的壳钻转 DOF 明确报错 |
| 梁荷载 | 沿用已有节点力矩、全跨局部/全局均布荷载、自重及转动端释放 |

反转节点法向时，同号 normal pressure 的全局方向随法向反转；同一个 global
surface traction 或重力保持原全局方向。二维 `body_force` 仍是 N/m³，不能拿来
代替此处面牵引。

## 原始结果与独立质量

`fea-shell-execution/1.0` raw 绑定 revision/plan/compiled hash、engine/adapter/recovery、
DOF/node 映射和稀疏 K，含所有请求工况、四个 Gauss 点的应变/曲率/剪切、
膜力/弯矩/剪力和上下表面应力，以及梁的原生截面结果。raw 明确 uncertified。

独立后处理不调用壳/梁求解器的单元刚度、B 矩阵或等效荷载函数：由冻结矩形
插值和梁应变能积分重建 K/f，检查实际原系统自由残差、支座反力、六分量平衡、
非零给定位移、离散能量、单元动作、坐标映射与独立 Gauss 恢复。重复点检查
保留每工况/指标最差结论以限制报告大小，不隐藏失败/警告。字段篡改或绑定变化
不能通过共享质量，Worker 仍执行原有最终鉴权、lease/fencing 和原子发布。

## 可查询字段

| 字段 | 单位 | 局部分量 |
| --- | --- | --- |
| `shell_membrane_force` | N/m | NXX、NYY、NXY |
| `shell_bending_moment` | N·m/m | MXX、MYY、MXY |
| `shell_shear_force` | N/m | QX、QY |
| `shell_surface_stress` | Pa | SXX、SYY、TXY；`surface_side=top/bottom` |

每条壳字段保存 local axes、法向、source/analysis ID、Gauss 编号、自然/全局坐标、
积分权重、精确 `mindlin_mitc4` formulation 和单位。`top` 为 `z=+t/2`，`bottom`
为 `z=-t/2`，不是全局上下；法向反转会交换对应的物理表面。应力按
`N/t ± 6M/t²` 恢复，为面内 plane-stress 分量，不声称给出了完整三维应力。
不做跨材料、跨法向或节点平滑；摘要极值保留 point/surface_side 身份，表示
实际 Gauss 采样范围，不是连续场全局极值保证。

沿用原有 summary/manifest/查询分页/分量投影/私有下载，不增加求解 HTTP 路由。
梁结果继续使用正 x 截面符号和已有控制站点。源静力有符号组合可用；额外后处理
派生组合/包络此阶段仍拒绝，不能把不同表面或积分点混为一个控制值。

## 启用与限制

服务与 Worker 的 `FEA_SOLVER_ALLOWLIST` 加入 `native-shell-3d`，计划明确选此引擎
并冻结上述 compiler policy。默认 allowlist 不改；旧 Pynite/梁 plan 不改写。
新共享后处理源码 pin 会使不具备旧 pin 的历史计划明确失效，应重新规划。

目前上限 6000 活动 DOF、2000 元素、32 声明工况、100000 个壳/梁观测点；
已知内存预检、实际 Worker 时间/内存/线程/输出限制和后处理行数预算继续有效。
这些是资源边界，不是大型工程性能承诺。

未开放三角壳、翘曲/一般四边形、任意斜面生产、Shell-Thin/Plate-Thin/Membrane
别名、空间 MPC、梁壳非匹配边 tie、曲壳、材料非线性、二阶、质量/动力和规范验算。
MITC4 对平板横向剪切的处理不等于已经认证一般曲壳的膜锁死行为。

可运行算例与实际证据见 [native-shell](../examples/native-shell/README.md) 和
[M23 note](../implementation-notes/M23.md)。Timoshenko 梁生产扩展仍按 M24 单独验收。
