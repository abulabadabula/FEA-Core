# ADR 0006：整规则能力与非持久化计划预览

日期：2026-10-23。状态：本地已实施，待审阅。

M02 只有最小 adapter/plan 契约，M07 提供编译，真实求解器/后处理/持久队列尚未实现。M08 需要可独立验证的选择与冻结，不能用测试能力冒充可执行平台。

复用原 CapabilityRule、SolverCapabilities、AnalysisPlan，向原类型添加兼容字段；旧 AnalysisPlan 的 execution 可为 null，但执行检查拒绝它。唯一 SolverAdapter 协议归 solvers/base.py，原 ports 路径重导出。新增能力仅在安装版本、初始化和可信验收 receipt 一致时发布。

每个规则代表一个联合验收集合，需求必须完整落在单一规则中。禁止将两个独立支持点取并集或拆开耦合模型。显式精确版本和自动确定排序共用匹配器；冻结后不能 fallback。编译 artifact/hash/settings、全部执行参数与版本进入计划 hash，资源预算与预测分开。

只新增授权的 revision 预览和项目能力读取，不创建进程内生产计划仓库或抢先实施 M13 的持久化。生产 factory 没有 adapter；显式 test_mode 的 fixtures 位于 tests，验证实际功能代码且不发布数值能力。真实生产适配器与 postprocessor 验收归 M09/M10/M11；计划保存、来源验证、授权重验和配额执行归 M13/M14/M15。

代价：预览 id 当前不能提交任务；收集整个模型的声明特征较保守；默认租户预算使用统一部署上限，后续注入持久配额策略。收益是 M08 能真实完成选择/hash/隔离验证，同时不制造假求解结果或第二套生产任务状态。
