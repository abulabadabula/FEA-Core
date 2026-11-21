# M24 第三步：多层静力基准、楼层与墙肢汇总

2026-10-29 开始实施，2026-10-30 完成验收。按用户“继续第三步”实施。
仅修改自有三维内核及必要的契约、
编译校验、能力、独立后处理、基准、测试和说明；保留原 selfcode、Pynite、
前端、鉴权、数据库、任务和 Worker 实现。

## 实现

- `domain/models.py`：可选 building、严格递增楼层、显式主节点/楼盖、上下监测对、
  单层墙肢面片。全部进入冻结 canonical snapshot 和 compiled/plan hash。
- `preprocessing/buildings.py`：活动自由度、标高、ID、预算、网格切面、墙肢范围/
  连通性/重复选择校验；未声明 building 的旧模型保持默认序列化。
- `postprocessing/buildings.py`：楼层位移/转角、层间位移及角、逐方向控制点、
  层剪力与合矩、墙肢顶底合力合矩；独立物理荷载平衡含 MPC、刚性端区和偏心。
- `domain/building_results.py`、共享结果/控制值契约：元数据保留接口、参考点、
  标高、层高、上下节点；现有结果查询按分量投影后仍保留可追溯位置。
- `native-connected-3d` adapter/recovery 升为 `/3`；新结果必须有显式定义，旧
  引擎不接收 building 标签。启动门控增加三组楼层/墙肢实际闭环至 17 组。
- 三层连续双柱解析基准、三层四柱周边梁与双向墙、刚性端区/自重版本；
  专项覆盖 EB/Timoshenko、正负/零荷载、有符号组合、墙/柱传力合计、参考点平移、
  薄壳与梯形厚壳面荷载、上侧支座、1/2/4 网格细化、跨切面刚性端区荷载裁剪
  及容差带内不外推实际荷载长度。

数值符号和限制见 [功能说明](../docs/building-static.md) 与
[ADR 0016](../docs/adr/0016-building-static-aggregation.md)。

## 验证

最终验收以 [本阶段回执](../examples/native-building/acceptance.json) 为准。
本子阶段 **READY_FOR_REVIEW**，并非用户 ACCEPTED；M24 整体仍 PARTIAL。
最终冻结 251 个应用 Python 文件；**1995 项完整普通测试通过**，含 31 项新增
专项，0 failure/error/skip，JUnit 595.171 秒。

真实 PostgreSQL 17.11 / Windows 隔离 Worker **3 + 8 = 11 项**串行通过：

- 三组新增楼层/墙肢发布、分量查询、控制点、鉴权及源版本不可变检查：
  `run-97ac7d9894eb44449c48d61b2e84da72`。
- 八组既有有效刚度/Timoshenko 生产回归：
  `run-e3cbcbf4944a41919b34cae3a5dd0fe0`。

不是全数据库套件。两实例均已停止，成功数据库数据已按既有 runner 清理，
日志、JUnit 和回执保留。无 Pynite、非 editable 安装的 **3 组 CLI + 3 组实际
Windows 隔离执行**均通过，结果存入各 `*.results.json`。重用此前已验证的
30 个锁定运行依赖，只替换本阶段 wheel，不声称重新解析了一套离线依赖。

Ruff/格式检查 256 个文件通过，Windows/Linux 目标 strict mypy 均为 251 个源
文件通过；218 个 Schema、45 条 OpenAPI 路径。真实 Linux 隔离执行未运行。
最终源码、wheel 和安装目录的 251 个应用源文件逐字节一致。原 selfcode 74 个
Python 文件、100 个既有 API/业务/存储/Worker/Pynite 实现及依赖锁均保持原样。

开发期间修复了两处边界：同名字段按分量查询要求一致的分量集合，最大层间
位移角因此改用 DX/DY 标量与独立 `building_controls`，明确非同时响应；刚性
端区近切面交点限制在真实线段内。另将所有截面集合累加改为按 ID 确定排序。
两次未完成普通回归在源码修改前主动停止；最终记录只采用最后冻结源码的完整
运行。早期三项 PG 查询失败记录 `run-c62afbab880944a6b625068c5715f3a8` 保留且
实例已停止；该次不计入通过验收。日志中的 30 秒线程转储为诊断阈值，最终是否
超时以 runner 的 `timed_out`、退出码及 JUnit 结果共同判定。

M24 整体仍 PARTIAL。此步骤不包含自动质量中心/刚度中心、自动楼层/墙肢生成、
规范设计、质量/模态、P-Delta、反应谱、时程或非线性；未声称与 ETABS 等效。
首版切面要求网格对齐，墙肢为明确面片节点接口，不能任意穿越单元。
