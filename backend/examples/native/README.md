# M09 实际数值示例

所有输入均为 synthetic 解析题，不是客户工程数据。材料/几何/荷载是本基准明确给定的 SI 参数。

- `../canonical/cantilever.json`：3 m 悬臂，E=200 GPa、A=0.01 m²、Iz=8.33e-6 m⁴，端部向下 1000 N。
- `../canonical/truss-axial.json`：同长轴杆，端部轴力 1000 N，支座仅约束真实平移 DOF。
- `../canonical/frame2d-released-udl.json`：6 m 梁，qy=-5000 N/m，构件两端 RZ 释放；无关的节点 RZ gauge 显式给零，内部端转角由凝聚恢复。
- `../plans/native-raw-request.json`：请求节点、反力和构件采样，全部默认求解参数会在 plan 中解析冻结。
- `solve_cantilever.py`：最小直接 Python 调用，使用同一真实 registry、plan、prepare 和 solve。
- `cantilever.raw.json`：实际固定 revision/plan/attempt UUID=...0009 的 CLI 等价输出，含完整稀疏/边界/单元恢复数据，quality_certified=false。
- `analytic-acceptance.json`：实际执行 14 个独立解析观测的期望/观测/误差/容差与源码 hash。源码修改会改变证据和 plan hash；文件用于审阅，不代替启动时真实验收。

从 backend 执行：

```powershell
uv run --no-sync fea solve-model examples/canonical/cantilever.json --request examples/plans/native-raw-request.json --revision-id 00000000-0000-0000-0000-000000000009
uv run --no-sync python examples/native/solve_cantilever.py
uv run --no-sync pytest tests/numerical/frame2d -q
```

本机 NumPy 2.5.4 / SciPy 1.18.1 的实际解析对比：

| 观测 | 独立解析期望 | 实际值 | 绝对误差 |
| --- | --- | --- | --- |
| 轴杆端 UX (m) | 1.5e-6 | 1.5000000000000005e-6 | 4.24e-22 |
| 悬臂端 UY (m) | -0.005402160864345739 | -0.005402160864345739 | 0 |
| 悬臂根反力 (N) | 1000 | 999.9999999999995 | 4.55e-13 |
| 简支/释放梁跨中 M (N·m) | 22500 | 22500 | 0 |
| 简支/释放梁跨中 UY (m) | -0.050645258103241296 | -0.0506452581032413 | 6.94e-18 |
| 轴杆沉降反力 (N) | 666666.6666666666 | 同期望 | 0 |
| 共享 frame/truss 末端 UX (m) | 3e-6 | 3.0000000000000013e-6 | 1.27e-21 |

位移基准容差为相对 2e-11、绝对 1e-13 m/rad，近零力/力矩绝对 1e-7 N/N·m。常应变/常曲率/刚体运动与一致荷载的独立 patch 测试，以及 1/2/4/8 元均布悬臂的精确节点/恢复场一致性测试另有更细的尺度说明，见测试文件；不是通用复杂结构的收敛或性能保证。

结果字段采用二维分量：translation=(UX,UY)、rotation=(RZ)、support_force=(FX,FY)、support_moment=(MZ)。纯桁架没有 RZ，不伪造 rotation/moment 零字段；自由 DOF 的 reaction 数组条目是残差。构件端作用力为局部方向，截面 N/V/M 的符号、均布荷载 bubble 和能量适用边界见 [数值约定](../../docs/native-2d.md)。这些 raw 文件不代表 M11 认证、设计规范验算或生产持久发布。
