# M11：统一后处理、组合与数值质量——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M09](M09-native-2d-frame.md)、[M10](M10-pynite-3d-frame.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

实现跨引擎一致的结果归一化、内力/应力采样、静力组合与数值质量门槛。

## 代码归属

postprocessing/、domain/results/ 的必要契约扩展、tests/numerical/postprocessing/、tests/contracts/results/。

## 接口与数据责任

RawResult → ResultBundle/ResultManifest；字段含 association、components、单位、坐标、对象/站点映射、case/time/mode 轴、availability mask 与 provenance。

## 实施步骤

1. 统一 nodal_translation/rotation、support_force/moment、member_force，明确分量和符号。位移 m/rad 与反力 N/N·m 分开字段。
2. 恢复梁内力/位移曲线与控制站点，处理荷载/截面不连续两侧值；采样误差与解析极值区分，不声称 21 点必然捕获真实峰值。
3. 实现同一线性系统的组合与逐分量 envelope，保留控制 case/位置和 min/max；谱、时程、非线性结果未有规则时拒绝通用 Linear Add。
4. 对每种分析执行适用残差、整体力/力矩平衡、约束满足和有限数检查；分别按平移/转动量纲归一化，阈值有模型尺度和误差依据。
5. 建立 quality passed/warning/failed 与诊断 artifact 规则；硬失败不能输出可用于设计的 succeeded。
6. 生成小 summary、manifest/field metadata 和 provenance；文件写入由 M12，发布由 M14，避免结果模块直接访问数据库。

## 必须通过的验收

- native/Pynite 的共同平面框架结果在已说明的假设下可比，符号映射有独立依据。
- 反力平衡包含等效节点荷载、给定位移和自重；内力端点与截面切向正号一致。
- 包络不同分量来自不同工况时正确记录，不制造一组同时发生的极值向量。
- 无效值/非模型 DOF 使用 mask，不填零冒充求解；manifest 可反查源实体。

## 范围边界

不把 von Mises/单一位移限值当完整设计验算，不开发大规模存储格式或 PDF 渲染。

## 交付与下一模块

结果 schema、质量报告和跨引擎 baseline；供 Worker 发布和查询 API 使用。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

