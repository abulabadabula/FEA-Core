# M23 继续：三角膜与一般平面四边形

日期：2026-10-29。本轮完善自有面内核，M23 整体仍 PARTIAL；明确几何/串行生产
子阶段 READY_FOR_REVIEW，非 ACCEPTED，Windows 多并发稳定性未验收。
范围为 CST/Membrane、一般凸平面 Q4/Membrane 和协变剪切 MITC4/Shell-Thick；
具体验收状态、源码和执行证据见 [acceptance.json](../examples/native-planar/acceptance.json)。
不将三角膜视为三角板壳，不把 Adini 推广到一般四边形。

## 代码与接线

- `preprocessing/planar_geometry.py`：纯几何有序局部轴、面积、CST/Q4 signed
  Jacobian；冻结 length/Jacobian 容差及边长/相对映射质量限制。拒绝凹、交叉、
  退化、翘曲和任意斜面；保留合法正反法向，不取 abs(detJ) 或重排节点。
- 新显式 `compiler.shell_policy="planar_surface_cartesian"`；旧两个矩形 policy
  与默认 reject 语义保留。CST 每节点两个面内 DOF，Q4 厚壳五个物理 DOF，
  共节点取真实并集，不加钻转刚度、弱弹簧或自动支座。
- `solvers/native/shell/isoparametric.py`：CST 一点、Q4 全积分膜/曲率，以及
  MITC4 边中点自然协变剪切插值后经 Jacobian 转成物理剪切；统一稀疏系统沿用。
  一般四边形的压力/牵引/自重积分 N*detJ，不能拿矩形 area/4 荷载替代。
- 原 `formulations` 分派到相应几何算子，保留矩形薄板/薄壳实际 Adini 实现。
  所有新 policy 面边要求匹配顶点，悬挂节点明确拒绝，不自动 tie 或合并 ID。
- `postprocessing/planar_surface_reference.py` 独立显式形函数、边切向/中点平均及
  闭式 2×2 映射重建；不调用数值算子或求解器。检查 K/f、给定位移、自由残差、
  六分量力矩平衡、能量、动作、膜/弯/剪、坐标/积分量和上下表面应力。
- 编译/原始/公开字段支持 shell3/cst_membrane，一个真实形心点；局部 raw 向量
  为18/24槽，与节点数和 formulation 联合校验。Q4/MITC4仍四点，Adini九点，
  原二维 plane 的拓扑/点号约束保留。缺失物理分量不填假零，膜不发布弯矩/剪力。
- adapter/recovery 为 native-surfaces/3，轻量版本发现保留；启动门控覆盖原8组和
  新5组实际 adapter→raw→独立质量闭环，原始数值解析观测28项。
  历史 plan/receipt 按其冻结 pin 检查，不覆盖旧验收或改变原默认 allowlist。
- 沿用已有 HTTP/Worker/权限/原子发布/查询。无新求解路由、依赖、锁、数据库
  迁移、前端或其他业务改动；204 domain schemas/45 HTTP paths 从实际模型导出。

精确数学、符号、几何和能力边界见 [契约](../docs/native-planar-surfaces.md)、
[ADR0013](../docs/adr/0013-native-planar-triangle-quadrilateral.md)。

## 独立数值依据

- 三角膜/四边形膜/四边形完整壳的物理矩阵秩3/5/14，六种刚体运动及零钻转。
  对多个平行四边形、梯形和一般凸四边形，膜、双轴/扭曲曲率、物理剪切 patch
  和独立能量解析通过；没有用自身 stiffness 生成 expected。
- 一般梯形面积1.15，独立鞋带面积/形心及第一面积矩为
  `integral(x dA)=.6`、`integral(y dA)=.665`；单位压力节点力幅值
  `.275,.3,.3,.275`。三角均匀牵引各 area/3，合力与物理合矩正确。
- CST/Q4 真实共系统拉伸解；三角膜与两根梁的 EA 传力、一般厚壳与斜边梁的
  弯曲/扭转常曲率传力，使用独立 continuum 边界力/矩和 EB 应变能端矩。
- 畸变4/8/16网格：CST/Q4膜的独立制造弹性解、MITC4 Mindlin/Navier 压力方板
  误差下降并低于各自1%标准；实际体力近似方式在测试明确。规则网格上的收敛
  不能当作任意极端畸变、曲壳或非匹配网格认证。
- 循环重排/反向法向、三个 Cartesian 面及面内旋转通过；补验 normal pressure
  随法向反转、global 自重不反转；混合 CST/Q4 字段保持各自 topology/formulation。
- 独立质量拒绝 K/f、膜/剪/应力/动作、点位置/权重、节点数/拓扑的篡改；
  非矩形 Adini、三角弯曲、非法几何/旧 policy/悬挂节点保持拒绝。
- 精确位移/转角 abs约1e-12、作用量1e-7 N/N·m、条带/传力 rtol2e-10；
  网格离散误差另用1%门槛，没有放宽数值残差或质量 policy。

## 实际执行

| 检查 | 已执行结果 |
| --- | --- |
| 完整普通回归 | **1849 passed**，418.45 s（JUnit418.408 s），0 failure/error/skip，含126项新几何专项 |
| 追加补充测试 | **3 passed**，3.93 s；在完整回归收集后新增的法向两项及混合CST/Q4质量一项，72明确deselected；不计作1852单轮 |
| 新几何真实 PG17.11 | **8 passed**，107.56 s，含三角/一般Q4、梁混合、压力/自重合力合矩、实际HTTP/隔离/发布/分页/权限/幂等 |
| 原空间梁真实 PG回归 | **5 passed**，106.86 s，含真实机构不发布 |
| 原膜/薄板/薄壳真实 PG串行回归 | **6 passed**，59.19 s |
| 原MITC4真实 PG串行回归 | **6 passed**，56.50 s，含机构不发布 |
| strict mypy | Windows/Linux目标各231源通过；Linux仅静态 |
| Ruff check/format | 应用、两新数值文件、新PG和重放脚本，235文件通过 |
| 正式基础wheel | 现有锁离线构建，30依赖+本包，无Pynite，231应用源与checkout字节一致 |
| 安装重放 | **8组实际CLI+Windows Job Object Worker**，独立解析位移或六分量合力合矩、共享质量全部通过 |

完整1849与补充3是两个互不重复的用例集合，合计1852项普通验证；本轮新增129项。
应用源码在最终完整回归、安装重放和PG验收前冻结，之后只补测试/文档。
普通和成功PG只有既有 Starlette/httpx 弃用 warning，依赖不改。

最终成功 PG 为四个独立新库的8+6+6+5项，不是25项单轮：
新几何 `run-6555cb060722442789e43711bbf9f94a`，
旧三行为 `run-33d2a29806b543e9b3bc6284034bd244`，
旧MITC4 `run-525e7fe9fb0c4056911a57a34602fc9c`，
空间梁 `run-298a34cefa884ae7b20dc2eb332c4bf2`。
均exit0、未超时、已停止，成功data按原规则清理；失败data/日志保留。

```powershell
# backend 下
.venv/Scripts/python.exe -m pytest -q --tb=short --junitxml=.pytest_cache/native-planar-full-final.xml
.venv/Scripts/python.exe -m pytest tests/numerical/shells/test_planar_pipeline.py -k "normal_pressure_reverses or mixed_cst_q4" -q --junitxml=.pytest_cache/native-planar-supplement.xml
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_planar_surfaces_production.py --timeout-seconds 600
.tools/native-planar-installed/Scripts/python.exe -I scripts/replay_native_planar.py
```

用当前最终测试文件重新执行完整普通命令将收集1852项；上述1849项是追加三项
测试之前已启动的真实完整回归，不修改其历史JUnit计数。

## 开发中观察与未验边界

- 扩大悬挂节点检查到所有新policy面后，遗漏一处固定四边遍历，导致三角面在
  registry启动门控被拒绝。初轮完整普通失败和PG
  `run-d5a2e67bd741492bb8c76ba147a7798f` 的8项setup错误保留；改为实际边数后，
  启动门控、完整普通、新PG、正式安装重放全部重跑，没有关闭或绕过门控。
- 三组旧类型PG并行回归期间，薄板/薄壳与MITC4两轮测试进程出现Windows
  access violation（0xC0000005），伴随30秒faulthandler线程转储；不是通过回执。
  `run-86b6ca98069241eab0087ca71ed9c050`、`run-f4ad679dcb0945098f2c61e2b8189e08`
  的日志/data保留。根因未定位，不改原Worker/进程监控代码或资源/质量门槛，
  采用串行重跑核对；串行通过不构成Windows多并发稳定性认证。
- 旧 selfcode74文件、Pynite engine数学、pyproject/uv.lock逐项对比上一回执未改。
- 任意斜面、翘曲/曲壳、三角板壳弯曲、非矩形Adini、空间MPC/非匹配tie、
  派生包络、非线性、质量/动力及生产Timoshenko仍关闭。无规范验算声明。
- 未跑全数据库、前端/browser、Linux实际隔离、云/S3、干净VM和大型结构；
  无commit/push/deploy，不放行G1/G2。并发测试进程异常另保留为运行时未验风险。
