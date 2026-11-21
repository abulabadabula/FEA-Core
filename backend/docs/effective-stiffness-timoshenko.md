# 三维有效刚度与 Timoshenko 梁

本阶段扩展 `native-connected-3d`，adapter/recovery 更新为 `/2`。
仍显式使用 `compiler.constraint_policy="spatial_rigid_3d"`，墙板采用既有壳 policy。
旧 Euler–Bernoulli 默认、材料/截面几何、自重定义和其他引擎的能力不变。
旧冻结计划不会使用新实现冒充原 pin，需要重新规划。

## 有效刚度输入

修正按**构件**定义，系数范围 `0 < factor <= 1`，默认 1。
必须填写非空 `basis`，记录用户选择的开裂或有效弹性假设。
程序不推定规范系数，也不同时叠乘“截面级”和“构件级”修正。
零值、布尔值和非有限值拒绝；不以极小正数替代零。
这些是给定工况范围的线弹性假设，不是自动开裂迭代或材料非线性。

Frame3D 的可选输入示例：

```json
"stiffness_modifiers": {
  "basis":"用户指定的有效弹性假设；示例数值不是规范推荐值",
  "axial":0.8, "torsion":0.3,
  "bending_y":0.4, "bending_z":0.5,
  "shear_y":0.7, "shear_z":0.8
}
```

| 系数 | 被修正的刚度 | 局部物理意义 |
|---|---|---|
| axial | EA | 轴向 |
| torsion | GJ | Saint-Venant 扭转 |
| bending_y | EIy | 局部 z 挠曲、绕 y 弯曲 |
| bending_z | EIz | 局部 y 挠曲、绕 z 弯曲 |
| shear_y | GAy | 局部 y 剪力，限 Timoshenko |
| shear_z | GAz | 局部 z 剪力，限 Timoshenko |

EB 没有独立剪切柔度，因此非 1 的 shear_y/shear_z 会拒绝。
原几何面积、惯性矩和密度仍存于原截面；自重、刚性区荷载及后续质量源不随刚度系数缩减。
本阶段未开放质量矩阵或模态求解。

Surface 的可选 `stiffness_modifiers` 使用相同 basis，并分别包含
`membrane_x/membrane_y/membrane_xy`、`bending_x/bending_y/bending_xy`、
`shear_xz/shear_yz`，均相对于壳的局部轴。
膜与弯曲本构采用明确的能量约定：

`A_eff = diag(sqrt(f_membrane)) A diag(sqrt(f_membrane))`

`B_eff = diag(sqrt(f_bending)) B diag(sqrt(f_bending))`

横向剪切本构的两个对角分量各自缩放。泊松耦合以对应系数的几何平均缩放，
保持对称、正应变能；不声称与 CSI 的全部修正细节等价。
物理厚度不变，上下表面应力仍为 `N/t ± 6M/t²` 的名义截面应力，
不代表裂缝局部真实混凝土应力或配筋验算。

Membrane 不接受弯曲/横剪修正；Plate-Thin 不接受膜/横剪修正；
Shell-Thin 不接受横剪修正。CST/Q4 膜、一般平面 MITC4 及矩形 Adini 使用各自原 formulation。
任意空间壳、三角弯曲、膜弯耦合与完整正交各向异性材料仍未开放。

## Timoshenko 输入与运动学

Frame3D 明确选择 `"formulation":"timoshenko"`。
Frame3DSection 除已有 A/Iy/Iz/J 外，必须给出：

```json
"Ay":0.008,
"Az":0.007,
"shear_area_basis":"effective_includes_shear_correction"
```

Ay/Az 单位为 m²，是**已经包含剪切修正系数的有效面积**。
程序直接计算 GAy/GAz，不再乘一次 κ，不按形状猜测缺失面积。
缺少成对面积或 basis 会拒绝。截面可同时由 EB 和 Timoshenko 构件引用，
显式 EB 构件保留 EB 理论，存储剪切面积不会自动切换 formulation。

保留两个主弯曲轴、12 个局部 DOF、Saint-Venant 扭转、小位移、小转角。
截面转角不等于位移斜率：`gamma_y=v'-theta_z`、`gamma_z=w'+theta_y`。
集中端载悬臂局部 y 位移：`P L³/(3 EIz_eff) + P L/GAy_eff`；z 向同理。
均布载同时恢复弯曲和剪切贡献。常量全跨均布载的一致端荷载与原 EB 数值相同，
但剪切柔度、释放内部转角和跨中场不同，不能只更换 K 而沿用 EB 挠曲线。

端释放对 K/f 一起凝聚，恢复梁内部截面转角；MPC/楼盖/刚性偏心臂仍只做一次
`u=Tq+u0`。端区只缩短弹性段，刚性区完整荷载合力、力矩照常回传物理节点。
梁 station 仍从弹性 I 面量起，带 `station_reference="elastic_face"`。

## 独立质量与使用

生产刚度采用 phi 形式；后处理独立从弯矩/剪力柔度积分重建 K/f，
不导入生产单元公式。另核对截面转角、刚臂/MPC、原坐标平衡及
`∫(N²/EA+T²/GJ+My²/EIy+Mz²/EIz+Vy²/GAy+Vz²/GAz)dx`
等于端力功与分布荷载功。结果失败时沿既有 Worker 规则阻断正式发布。

示例均为 synthetic 数值基准；其材料、剪切面积和系数不是项目设计参数。
完整 JSON 和冻结请求位于 `examples/native-effective/`，例如：

```powershell
fea solve-model examples/native-effective/modified.json --engine native-connected-3d --request examples/native-effective/modified.request.json --normalize
```

当前实现、验证与未运行范围见 [M24 记录](../implementation-notes/M24-effective-timoshenko.md)，
证据见 [acceptance.json](../examples/native-effective/acceptance.json)，
理论与取舍见 [ADR 0015](adr/0015-effective-stiffness-timoshenko.md)。
楼层/墙肢结果汇总、质量/模态、P-Delta 与地震谱仍是后续独立步骤。
