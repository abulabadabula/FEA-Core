# M23 后续：其他自有三维矩形面单元

日期：2026-10-29。用户要求继续完成其他类型的面单元；本轮实现 Membrane、
Plate-Thin、Shell-Thin 的独立数值内核及必要后端接线。M23 整体仍 PARTIAL；
本子阶段 **READY_FOR_REVIEW**，非 ACCEPTED；不能推断一般板壳或动力已完成。

## 改动与物理含义

- `solvers/native/shell/formulations.py` 实现 Q4 膜、12 参数非协调 Adini 薄板、
  Q4+Adini 薄壳。用实际角点挠度/斜率求解多项式系数；薄板无横向剪切柔度。
  原 MITC4 数学保留，只给原单元容器增加 behavior/薄插值系数。
- `preprocessing/shell_geometry.py` 按不同位移空间分配每节点 2/3/5 个物理
  DOF；编译器取真实并集，纯膜/板不增加未提供的刚度。新显式
  `rectangular_surface_cartesian` policy 开放三个新行为；旧 MITC4 policy 仍只
  接受 Shell-Thick，默认 reject。几何仍为平行 XY/XZ/YZ 的有序矩形。
- 新 policy 的刚体预检查比较实际激活空间可见的刚体运动秩，避免错误要求纯膜
  或纯板约束不存在的六种运动；真实奇异性仍由缩放稀疏 LU 与质量检查决定。
- 薄板的完整 3×3 积分同时生成刚度和含角点矩的一致横向荷载。膜的法向
  荷载、板的切向荷载，包括自重，在计划和求解中逐个拒绝；即使连接梁也不忽略。
- `postprocessing/surface_reference.py` 从显式闭式形函数独立求导/重建，
  不调用数值内核的多项式解、矩阵、荷载或恢复函数。独立检查膜/弯曲能、K/f、
  边界、位移、反力、整体平衡、表面应力和薄板的 `Q=div(M)`。
- 九点薄板/薄壳与四点膜/MITC4 有不同 formulation 标签。raw/字段/摘要保留
  点编号、自然/实际位置、积分权重、局部轴和上下表面；膜不发布弯/剪字段，
  纯板不发布膜力，未激活节点分量仍为 null/false。plane 和 MITC4 四点索引上限
  在各自元数据验证中保留，未全局放松成九点。
- `shell/version.py` 提供轻量冻结版本；adapter/recovery 升级为 native-surfaces/2，
  新规则各自验收，启动门控通过八组纯面/梁面实际适配器与独立后处理闭环。
  旧计划按原 pin 检查，不重写历史；前述阶段的验收回执不覆盖。
- 无新 HTTP 求解路由、数据库迁移、依赖或锁改动。204 domain schemas、45 HTTP
  paths 从实际模型重新导出；不修改前端、认证、队列、ORM、旧 selfcode 或 Pynite 数学。

完整输入/数学/正号/输出与边界见 [契约](../docs/native-surface-behaviors.md) 和
[ADR 0012](../docs/adr/0012-native-rectangular-surface-behaviors.md)。

## 独立数值依据

- 三类单元物理刚度秩分别 5/9/14；六种刚体运动及不适用 DOF 严格零刚度。
- 膜常应变、薄板双轴/扭曲常曲率的独立能量；Adini 空间内 9 种二阶及以上
  多项式的曲率和 `Q=-D*grad(laplacian(w))` 逐点解析校核。
- E、t 缩放分别验证膜的 E*t、弯曲的 E*t³；纯端矩条带和梁面传力使用
  独立 `EI_plate+2*EI_beam`，膜梁轴向使用 `E*t*b+2*E*A_beam`。
- 无剪切柔度的端力条带 `-F*L³/(3EI)`，压力/横向自重一致荷载的端挠度
  `-q*b*L^4/(8EI)`，及独立总反力/力矩；不拿 MITC4 厚板响应当薄板参考。
- 独立 Kirchhoff 双 Fourier/Navier 简支方板压力解，4/8/16 网格误差下降且
  最终小于 1%；这不是畸变/非匹配网格收敛声明。
- 三个 Cartesian 面之间及面内转动的协变，法向/表面身份，兼容梁混合的真实
  load transfer；悬挂节点、旧/default policy、非法面荷载和不存在的输出明确拒绝。
- 独立质量拒绝 K、f、曲率、剪力、应力、节点矩、formulation、坐标、积分
  权重和缺失点的篡改。近零精确值 abs 约 1e-12 m/rad、1e-7 N/N·m，
  条带相对容差 2e-10；离散网格收敛另用 1% 标准，没有放宽求解残差。

## 执行记录

| 检查 | 最终实际结果 |
| --- | --- |
| 完整普通回归 | **1723 passed**，490.84 s；0 failure/error/skip；含 **115 项新增**其他面单元专项，原 66 项 MITC4 专项仍通过 |
| 新面单元真实 PostgreSQL 17.11 | **6 passed**，112.77 s；三种行为纯面/梁面、压力/自重、实际 HTTP/隔离/发布/分页/权限/幂等 |
| 既有 MITC4 真实 PG 回归 | **6 passed**，105.15 s；含真实钻转机构失败且不发布 |
| 既有 native-3d 真实 PG 回归 | **5 passed**，72.97 s；含真实梁机构失败且不发布 |
| strict mypy | Windows/Linux 目标各 **228 源文件通过**，Linux 仅静态 |
| Ruff check/format | 应用、本次面测试/新 PG/重放脚本通过，234 文件格式通过 |
| 正式基础 wheel | 既有锁离线构建，30 依赖+本包，无 Pynite；228 个应用源与 checkout 字节一致 |
| 正式安装实际重放 | **6 组 CLI+Windows Job Object Worker** 和独立质量/解析量全部 passed |

三组 PG 为独立新测试库运行，不是一个 17 项单轮：
新面 `run-6b3f696e22214c189a6a3aa1483bc223`，
MITC4 `run-3537575c80a64fa6b8d6509cf403e31a`，
空间梁 `run-fadc61b8693c4326a40c7a56d6a592d3`。
均 exit0、未超时、已停止，成功 data 已清理，回执/日志保留。
只有既有 Starlette/httpx 弃用 warning；本轮不修改依赖。

最终数字与 source/wheel/JUnit/PG 绑定见 [acceptance.json](../examples/native-surfaces/acceptance.json)。
已独立完成的新行为正式安装包六组 CLI/Windows Job Object 重放见
[installed-replay.json](../examples/native-surfaces/installed-replay.json)，不含 Pynite，
228 个应用源文件与 checkout 字节一致。Windows/Linux 目标 strict mypy 各 228 源通过；
Linux 为静态目标，未声明实际 Linux 运行。

```powershell
# backend 下；源码应在启动测试/规划前冻结，勿在子进程校验期间格式化
.venv/Scripts/python.exe -m pytest -q --tb=short --junitxml=.pytest_cache/native-surfaces-full.xml
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_surface_behaviors_production.py --timeout-seconds 600
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_mitc4_production.py --timeout-seconds 600
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_native3d_production.py --timeout-seconds 600
.venv/Scripts/python.exe -m mypy src/fea_backend
.venv/Scripts/python.exe -m mypy --platform linux src/fea_backend
.tools/native-surfaces-installed/Scripts/python.exe -I scripts/replay_native_surfaces.py
```

初轮两项旋转测试误用了与原梁不同的 reference_axis，修正测试输入，使非方截面
随模型一起旋转；数值内核公式/参考值/容差未因此改变。初轮新 PG 文件漏导入
共享 registry fixture，六项 setup error；补齐测试导入后完整新库重跑，失败回执
`run-9bcab5d6cd9b4a668500542a0b2727ff` 和 data 按原规则保留，不作通过证据。

## 剩余范围

Adini 是非协调矩形单元，不声称 C1/BFS。薄单元边上的悬挂节点拒绝；三角面、
一般/翘曲四边形、任意斜面、空间 MPC/非匹配 tie、派生包络、非线性、质量/
模态/谱/时程和生产 Timoshenko 继续关闭。没有完整壳参与的纯 Membrane+Plate-Thin
多行为模型尚无生产 capability rule。只覆盖明确共节点兼容空间 EB 连接，不能
从显示相邻或组装可行推断其他连接已验收。

未运行全数据库、前端/browser、Linux 实际隔离、云/S3、干净 VM 或大型结构。
没有 commit/push/deploy；不因此放行 G1/G2，也不将 M23 整体标为完成。
