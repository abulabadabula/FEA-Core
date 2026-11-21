# M22 / M24 自有三维刚性连接阶段

2026-10-29。本对话按用户要求实现三维刚性楼盖/MPC、梁墙连接、完全刚性端区及偏心。
范围仅为自有三维内核和必要的编译、冻结计划、结果契约、CLI、测试、文档接线。
保留原 selfcode、Pynite 数学实现、数据库、鉴权、Worker 调度和前端。
这是显式 `native-connected-3d` 子阶段；旧二维 Body/Diaphragm 命令的三维范围不变。
M22/M23/M24 整体仍为 PARTIAL，不代表已满足 ETABS 多高层全部分析/设计需求。

实现和使用契约见 [三维连接说明](../docs/spatial-connections.md)，
取舍见 [ADR 0014](../docs/adr/0014-native-spatial-connections.md)。

## 实现

- `domain/spatial_connections.py`：源方程、稀疏仿射映射、偏心/弹性面几何、工况约束作用。
  canonical Frame3D 可选 `end_geometry`，未使用时保留旧序列化。
- `preprocessing/spatial_connections.py`：支座与 MPC 联合缩放消元，拒绝矛盾/相关方程。
  支持同标高 XY 刚性楼盖、重合 Equal、选择物理 DOF 的 Body 和独立链式组。
- `preprocessing/rigid_ends.py`、`rigid_zone_loads.py`：全局偏心、形心线、刚性端区、
  确定性内部弹性面、全跨均布/自重刚性区的精确合力和力矩。
- `solvers/native/spatial_constraints.py`：一次 `TᵀKT` 多 RHS 求解、非零 `u0`、
  原坐标恢复和支座/MPC 乘子分离；提供后续质量矩阵同变换接口。
- `solvers/native/connected3d/`：显式生产引擎、能力/注册门控、解析及真实规范化启动校核。
  复用已验空间 EB 和笛卡尔平面壳装配，旧引擎明确拒绝新连接数据。
- `postprocessing/spatial_connections.py`：不导入求解器/约束编译器，独立重建源方程、
  刚性面与源荷载，核对秩、仿射映射、相容性、支座/MPC 作用、平衡和能量。
  物理支座与 MPC 作用分开，弹性面字段可追溯，梁 station 明确从弹性面量起。
- 墙边检查仅对显式覆盖该边两顶点和活动平移的 Body 参考点放行；
  缓存源约束与活动平移，每次验证只解析一次 canonical 快照。

## 验收记录

最终冻结源码：241 个应用 Python 文件；**1911 项单轮完整普通测试通过**，
其中 59 项为本阶段新增数值/拒绝路径专项。真实 PostgreSQL 17.11 / Windows
隔离 Worker 三轮串行专项 **6 + 5 + 8 = 19 项通过**，不是整个数据库测试套件。
非 editable、无 Pynite wheel 的 6 类 CLI 和实际隔离子进程回放通过，
241 个应用文件在工作区、wheel、安装目录逐字节相同。
Ruff、245 文件格式检查、Windows/Linux 目标 strict mypy 241 源文件通过；
210 个 JSON Schema 和 45 个既有 OpenAPI 路径已导出。Linux 实际隔离进程未运行。
普通/数据库测试均有既有 Starlette TestClient 弃用警告，不影响通过。
74 个原 selfcode Python 文件、100 个鉴权/API/应用/数据库/Worker/Pynite 实现文件
以及 pyproject/uv.lock 与上一冻结基线一致。前端未修改。

最终验收以 [acceptance.json](../examples/native-connected/acceptance.json) 及其引用的
冻结源码、完整 JUnit、真实 PostgreSQL 收据和安装回放为准。
`ordinary-pre-cache-tests.xml` 是墙边解析缓存优化前的 1898 项完整通过记录；
另有 4 项表面类型补测。最终完整回归单独记录，不能混称为优化前单轮 1902 项通过。
`ordinary-pre-oblique-tests.xml` 是缓存优化后、斜梁荷载修正前的 1902 项完整通过记录。
随后额外发现斜梁全局荷载双重轴转换产生的舍入分量使独立源校验拒绝，
已改为刚性区直接使用 canonical 全局荷载/重力，并增加三个方向 × 全局/局部/自重
共 9 项回归；最终重新冻结源码、构建安装包并单独执行完整回归。

覆盖六方向偏心/刚臂解析柔度、均布/自重与端区荷载守恒、楼盖扭转、梁墙力偶、
梁端释放内部转角、主/从支座沉降、混合链式组、独立稠密鞍点参照、质量同变换、
重复/矛盾/几何/资源拒绝、raw 篡改检测，以及 Membrane/CST/Plate-Thin/Shell-Thin 连接。
59 项新增数值专项包含一般空间斜梁的刚性区荷载源向量守恒。

实际数据库验收最初误用了可读取本项目的第二个 fixture 身份断言跨租户拒绝；
六类算例在最后一个断言之前的提交/求解/发布/查询均完成。失败实例和日志保留，
测试改为第二身份可读、第三跨租户身份 404、匿名 401；未修改鉴权代码。

新环境的 uv 离线 Windows wheel 元数据不足，不能声称全新离线依赖解析成功。
复用前阶段已锁定的 30 个基础依赖，核对其 RECORD SHA-256 和复制字节，
随后安装新构建的非 editable wheel；记录见 `runtime-reuse.json`。
应用源码与 wheel/安装目录的 241 个 Python 文件必须逐字节相同，无 Pynite。

## 明确边界

参考节点必须已有真实活动自由度；不创建虚拟控制节点。Body 需要显式节点组和 DOF。
端区为六自由度完全刚性，区别于 CSI 仅针对弯曲/剪切的部分刚域系数；
没有自动端区尺寸推断、半刚性弹簧、任意向楼盖、P-Delta、动力、非线性或规范设计。
刚性端区不和自动已有节点分裂同时使用。已有平面壳、规模和结果组合边界保留。
历史 Windows 多个 PostgreSQL pytest 父进程并发访问异常未归因，本阶段生产专项串行运行，
不对并发稳定性或 Linux 实际隔离运行作新增认证。
