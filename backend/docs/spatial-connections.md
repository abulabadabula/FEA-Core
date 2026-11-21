# 自有三维楼盖、MPC、梁墙连接和刚性端区

后续 `/2` 已加入 [有效刚度与 Timoshenko](effective-stiffness-timoshenko.md)；
本文件仍描述原连接功能，历史验收保持各自冻结源码。

本阶段使用独立引擎 `native-connected-3d`。服务和 Worker 的 allowlist 必须显式包含它。
编译设置为 `constraint_policy="spatial_rigid_3d"`；包含墙板时再显式设置
`shell_policy="planar_surface_cartesian"`。旧二维及 `native-3d`、`native-shell-3d`
引擎不会隐式接收新约束或偏心定义。

## 楼盖与梁墙连接

楼盖仍沿用 canonical `constraints`：

```json
{"id":"floor1","kind":"Diaphragm","node_ids":["master","col1","col2"],
 "dofs":["UX","UY"],"diaphragm":{"plane":"XY","reference_node_id":"master"}}
```

所有节点必须位于同一 Z 标高。参考节点必须已有真实构件提供的 UX/UY/RZ；
约束从节点 UX/UY 随参考平动和绕 Z 转动，保留从节点 UZ 与自身转角。
当前不创建无刚度的虚拟控制节点，也不支持任意方向或半刚性楼盖。

`Body` 显式指定 `body.reference_node_id` 和从节点需要连接的 `dofs`。
参考节点需有真实六自由度，所有选中从自由度也必须真实存在。
采用小转角关系 `u_s=u_r+theta_r×(x_s-x_r)`；选中的转角与参考转角相等。
梁墙连接应给出有实际宽度的墙节点组，通过平动力偶传递面内弯矩，不补造墙面内钻转自由度。
例如 XZ 墙上的有限宽顶边可连接 UX/UY/UZ/RX；需按具体连接明确扭转约束，
只连接共线平移点可能留下绕连线转动的机构。
墙边内部的梁参考节点只有在显式 Body 连接覆盖该边两端及全部活动墙平移时才接受。
一般悬挂节点仍拒绝。示例 `wall.json` 包含墙顶刚性区及梁的端区。

`Equal` 限于重合节点同名物理自由度；非重合节点使用 Body。
支持独立或链式混合组、主/从节点实际支座及非零给定位移。
支持条件与 MPC 统一做缩放稀疏消元：`u=Tq+u0`，只计算一次 `TᵀKT`。
矛盾、重复或线性相关方程直接拒绝，不丢弃约束、不采用罚刚度。
质量检查独立重建源方程，核对 `AT=0`、`Au0=b`、相容性、乘子、原系统平衡和能量。
相同的 `congruent()` 接口可供后续质量矩阵使用；本阶段没有开放模态或地震分析。

## 梁偏心与端区

Frame3D 增加可选字段，长度单位 m，偏心为全局 XYZ：

```json
"end_geometry": {
  "offset_i":[0,0,0.2], "offset_j":[0,0,0.2],
  "rigid_length_i":0.4, "rigid_length_j":0.3
}
```

先把物理节点加上各端偏心形成形心轴，再沿该轴从两端扣除刚性长度。
剩余正长度是实际 EB 弹性段。物理节点至弹性面的连接为六自由度完全刚臂。
长度和偏心必须显式给出；不从截面、墙厚或相邻构件自动推断。
端部释放作用在弹性面；物理节点转角、刚臂转角和释放后的梁内部转角分别恢复。
均布荷载及自重覆盖完整形心线：弹性段一致荷载加刚性段在原节点的精确合力、力矩。
刚性臂偏心段自身不增加额外质量。偏心导致的力矩由同一运动学变换传递。

这是**六自由度完全刚性**端区，轴向和扭转也不产生弹性变形；与 ETABS
仅针对弯曲/剪切的部分刚域系数含义不同，当前不提供该系数。
刚性端区不能与 `split_at_existing_nodes=true` 同时使用，需显式分段后逐段定义。
梁墙节点组定义的是用户指定的刚性连接范围，不代表自动网格或连接设计验算。

## 结果、运行与边界

- `nodal_*`、`support_*` 只返回原物理节点；支座反力与 MPC 作用分开。
- `constraint_force`、`constraint_moment` 只标记实际参与 MPC 的分量，未参与者为 null。
  内部弹性面约束结果附 `generated_for_member` 和 `rigid_reference_node_id` 以追溯原节点。
- `member_*` 仍按原构件 ID 返回，带 `station_reference="elastic_face"`；
  station 从弹性 I 面算起，不在刚性区伪造应力和挠曲场。控制站点也携带该基准。
- raw 采用 `fea-connected3d-raw/1.0`，包含冻结约束变换及各工况物理支座反力、MPC 作用、乘子。
- 保持线弹性、小转角、EB 梁和既有笛卡尔平面板壳范围；6000 原自由度、2000 构件、32 工况。
  不开放弹簧、非线性、P-Delta、施工阶段、任意空间壳或 ETABS 规范设计。
- 示例及请求见 `examples/native-connected/`，运行：

```powershell
fea solve-model examples/native-connected/wall.json --engine native-connected-3d --request examples/native-connected/wall.request.json --normalize
```

实现依据和取舍见 [ADR 0014](adr/0014-native-spatial-connections.md)。
测试和安装包验收以 [本阶段回执](../examples/native-connected/acceptance.json) 为准；
历史回执对应各自冻结源码，不代表当前源码重新验收。
