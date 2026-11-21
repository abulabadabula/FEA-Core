# M22 偏心XY刚性楼板：二维离线子阶段

本文件记录独立离线接口与当时验收；后续已完成的生产接入见[生产文档](diaphragm-production.md)，历史离线回执保持原pin。

本子阶段提供2D frame/truss的XY刚性组，入口为 `diaphragm-solve/check` 与显式编译策略 `diaphragm_xy_2d_offline`。这是已有活动UX/UY/RZ参考节点的运动学约束；不执行3D楼层分析，不改变Pynite计算内核。生产plan/Worker、plane/shell/3D MPC、Body、Equal混用、重叠组和组合/包络保持关闭。

专用DiaphragmSolveRequest/CLI默认填入该离线策略；普通编译/API默认仍为reject。若显式提供compiler对象，应包含该策略，否则按普通默认值拒绝。

每组必须提供 `diaphragm: {"plane":"XY", "reference_node_id":"r"}`，参考节点须包含在node_ids中并具有原活动UX/UY/RZ；dofs恰为UX/UY。其他节点需要UX/UY，其已有转角仍独立，不创建虚拟转角、支座或弱弹簧。参考RZ定义本组的刚体转动，意味着参考连接与该转角相容；不代表把所有构件端转角锁成相等。组可有多个但节点必须互不重叠。

## 几何与数学

对原参考坐标r和每个节点s，令dx=xs-xr、dy=ys-yr：

```text
ux_s = ux_r - dy*theta_r
uy_s = uy_r + dx*theta_r
u = T q + u0
Kr = T.T K T
fr = T.T (f - K u0)
```

编译器记录原DOF、明确的参考节点/坐标、XY平面、各偏心、方程和稀疏T/u0。只输出映射，实际变换在专用数值层施加一次。所有节点须共用参考Z；非共面XY先报 `DIAPHRAGM_NOT_COPLANAR`，共面3D也明确拒绝。二维canonical本身要求Z=0。不把偏心约束替换成Equal平移。

对每组使用三个刚体广义坐标，按组跨度缩放转角以处理量纲；物理支座成为小型独立方程。SVD相对阈值1e-12识别数值秩，QR选主元，再solve求自由基和非零u0，不求全局逆。重复/重叠/循环组、失活DOF及冗余或矛盾支座均拒绝，不删方程后宣称满足。每组最多三个独立支座方程；其他构件转角支座仍按原DOF处理。极小跨度（不超过length_tolerance）或非有限映射拒绝。

实际变换K的缩放稀疏LU检查机构与病态；compile-ready不表示稳定性已验，报告保持analysis_ready=false/stability_checked=false。多工况共用一次分解，每个工况均含-Ku0。全给定位移时q为空、零次分解。

## 力和独立检查

方程为 `u_slave-u_reference-arm*theta_reference=0`。作用符号是 `K*u=f+r_support+C.T*lambda`，lambda单位N；参考点的C.T作用自动包含力臂产生的N·m。先恢复实际物理支座反力，再由从节点残差恢复唯一lambda，从节点不因运动学关联变成支座。构件端释放与沿杆结果从原局部系统恢复，独立的从节点转角及释放端内部转角不能填零。

检查器独立用原源坐标重建C，核对C*T=0、C*u0=0、自由基维数、物理支座行、实际位移兼容和展开；独立EB三点积分/释放凝聚重算K/f及成员输入。对照原/变换K、源荷载、C.T*lambda、物理反力、原系统平衡、能量/虚功及成员结果。刚性组的约束力合力/合矩应自平衡，与非共点Equal可提供力偶的语义不同。质量通过不代表规范设计验算。

`transform_square(A,reduction)` 提供稀疏T.T*A*T接口供未来质量组装使用，保留偏心的平移-转动质量耦合；静态u0不改变M。没有质量源组装或模态计算。

资源限制沿用50000原活动DOF、32声明工况、100000成员采样、1000000保守质量工作量和64MiB raw；严格JSON请求10MiB、policy 1MiB。输出为offline_diaphragm_raw，质量/发布标记始终false，独立check另存。普通native、Equal生产、plane和Pynite adapter及普通native kernel显式拒绝此编译数据。

## 运行与证据

```powershell
.\.venv-m20-installed\Scripts\fea.exe diaphragm-capabilities
.\.venv-m20-installed\Scripts\fea.exe diaphragm-solve examples/diaphragm/eccentric-2.request.json
.\.venv-m20-installed\Scripts\fea.exe diaphragm-check examples/diaphragm/eccentric-2.request.json --result examples/diaphragm/eccentric-2.raw.json
.\.venv-m20-installed\Scripts\python.exe scripts/replay_diaphragm.py --python .venv-m20-installed/Scripts/python.exe
```

CLI是离线子进程，不声称经过Worker Windows Job Object隔离。重放会更新合成算例和replay.json；acceptance.json保留验收时的文件快照，重放后需重新核对hash。历史Equal/M21回执保持原pin。见 [算例](../examples/diaphragm/README.md)、[阶段记录](../implementation-notes/M22-diaphragm.md)。下一仍为楼板生产接线，再Body；3D继续PyniteFEA3.2.0，自有3D/M24延期。
