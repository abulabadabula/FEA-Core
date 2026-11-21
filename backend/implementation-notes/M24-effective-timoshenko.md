# M24 第二步：有效刚度和 Timoshenko 生产能力

2026-10-29。对应此前对话建议的第二步，由用户明确授权。
范围仅为自有三维内核和必要契约、编译、独立后处理、能力、测试、文档。
不改前端、原 selfcode、Pynite 数学实现、鉴权、数据库、队列或 Worker 调度代码。
M24 整体继续 PARTIAL，后续动力、二阶和规范设计不在本阶段。

## 实现范围

- `domain/models.py`：显式 Timoshenko、成对 Ay/Az 和剪切修正来源，
  六项 frame/八项 surface 有效刚度系数及必填假设 basis；旧默认序列化保留。
- `preprocessing/effective_stiffness.py`：显式策略、完整参数、活动应变通道校验。
  编译保存原物理截面与构件修正，不推定规范值、不重复叠乘，不改自重。
- `solvers/native/frame3d/properties.py`、`timoshenko.py`：有效 EA/EI/GJ/GA、
  精确常截面剪切柔性位移场，复用原闭式刚度、恒定均布一致荷载和 K/f 释放凝聚。
- `solvers/native/shell/modifiers.py`：对各膜/弯/剪通道做正能量本构缩放，
  使用各 formulation 的原算子重组 K；厚度/密度和面荷载均保留。
- `postprocessing/shear_reference.py`：独立互补柔度积分和虚功重建 K/f；
  `recovery.py` 分离截面转角/位移斜率并补充转角极值点；
  `shell.py` 独立本构、连续弹性应变能、未释放端截面转角、原系统平衡检查。
- `native-connected-3d` adapter/recovery 升为 `/2`，四类整规则同时区分
  EB/Timoshenko/有效弹性属性；新能力不进入旧引擎。
  启动门控含 8 项解析观测和 14 组真实 adapter/raw/独立质量闭环。

输入、单位、本构约定和适用边界见 [功能说明](../docs/effective-stiffness-timoshenko.md)。

## 验证记录

本子阶段 **READY_FOR_REVIEW**，不代表用户 ACCEPTED；M24 整体仍 PARTIAL。
最终冻结 247 个应用 Python 文件，**1964 项完整普通测试单轮通过**，
包含 53 项新增专项，0 failure/error/skip；JUnit 以本阶段回执为准。
真实 PostgreSQL 17.11 / Windows 隔离 Worker **8 + 6 + 8 = 22 项**串行通过，
分别覆盖新有效刚度/Timoshenko、既有 MPC/偏心、原平面壳；不是全数据库套件。
所有临时实例已停止，成功数据按原 runner 清理，日志/回执保留。
无 Pynite、非 editable wheel 的 **8 类 CLI 和实际隔离进程回放通过**；
247 个应用源码在工作区、wheel 和安装目录逐字节相同。
Windows/Linux 目标 strict mypy 247 源通过，Ruff 及 251 文件格式检查通过；
212 个 domain JSON Schema 和 45 个既有 OpenAPI 路径已导出。
仅有既有 Starlette TestClient 弃用 warning，未修改该依赖。
74 个 selfcode Python 文件和 100 个鉴权/API/应用/数据库/Worker/Pynite 实现文件
与前阶段基线一致，pyproject/uv.lock 不变，前端未修改。

最终以 [本阶段验收](../examples/native-effective/acceptance.json) 绑定的冻结源码、
完整 JUnit、实际 PostgreSQL 收据及 wheel/安装回放为准；不覆盖上一阶段回执。
53 项新增专项覆盖六方向独立柔度、两个剪切方向的固定/双铰均布场、
深/长细极限、空间轴旋转、分项刚度、CST/各壳类型、泊松耦合 patch、
原质量/自重不变、沉降/符号组合、偏心端区/楼盖/梁墙连接、原始数据篡改、
无效数值/缺属性/未活动修正通道/旧引擎拒绝。
完整回归前的定向集 414 项通过；最终冻结源码后另行完整回归和生产验收。

开发时修正了独立壳本构局部变量遮蔽几何长度、积分权重类型名复用，以及
修正系数允许布尔值的问题；保留严格浮点类型和原数值容差。
无依赖或 lock 变更。非 editable wheel 复用此前验证的无 Pynite 基础运行环境，
只更新本包，不声称重新从网络或空缓存安装全部依赖。

## 边界与后续

系数为用户明确的 `(0,1]` 线弹性缩减，不是开裂自动迭代，不含零刚度近似。
壳耦合系数用对角缩放的几何平均，名义应力不冒充裂缝/纤维材料应力。
只有明确有效剪切面积的主轴 Timoshenko；不含翘曲、剪心偏移、非对称截面耦合。
上一阶段的刚臂、楼盖方向、平面壳、资源和派生结果边界保持。
没有动力/质量矩阵、P-Delta、非线性、自动配筋或规范验算。
实际 Linux 隔离、整栋高层性能与 Windows 多个 PG pytest 并发稳定性未新增认证。
下一步仍按原建议：小型多层框架—剪力墙静力基准及楼层/墙肢内力汇总。
