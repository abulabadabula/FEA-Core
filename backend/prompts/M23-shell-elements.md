# M23：板壳单元与梁壳混合分析——代码生成提示词

阶段：P2；相对工作量：XL（不是工期承诺）。

前置模块：[M10](M10-pynite-3d-frame.md)、[M11](M11-postprocessing-quality.md)、[M21](M21-analysis-meshing.md)、[M22](M22-mpc-connections.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

引入已验证的 plate/shell formulation 及明确支持的梁壳混合分析，逐项对应前端 shell behavior。

## 代码归属

solvers/*/shell/ 或 solvers/pynite_adapter/ 扩展、preprocessing/shells/、postprocessing/shells/、tests/numerical/shells/。

## 接口与数据责任

区分 Shell-Thin/Shell-Thick/Membrane/Plate-Thin；result 区分 membrane force N/m、bending moment N·m/m、shear N/m、应力 Pa 及 top/bottom/积分点。

## 实施步骤

1. 先做上游/自有 formulation 评估和 ADR，锁定一个可验证子集；不能把所有前端 behavior 全映射到同一个 quad。
2. 实现网格节点序、局部轴/法向、厚度/材料与有效 DOF；说明 drilling DOF、剪切/膜锁死及适用范围。
3. 接入 surface traction、normal pressure 和自重的不同物理语义及一致等效荷载；不与 2D body force 混淆。
4. 恢复膜力、弯矩、剪力、上下表面应力和有效结果位置；跨材料/边界不默认平滑。
5. 只在 M22 明确支持的连接下组合 frame/shell，验证 load transfer；一个耦合模型用兼容统一系统求解。
6. 每种 behavior 注册独立能力和限制，尚未支持者保留导入/检查但阻断计算。

## 必须通过的验收

- 膜 patch test、板弯曲基准、刚体运动、网格收敛和厚度/刚度缩放通过。
- 壳法向反转与局部/全局变换有可预期结果，top/bottom 不颠倒。
- 梁壳连接有独立小模型和整体力/力矩平衡证明；失配连接不静默接受。
- 未支持 behavior、扭曲/退化单元和缺参数被定位；渲染正常不计数值验收。

## 范围边界

不同时从零实现全部薄厚壳理论，不把上游声明当本平台认证，不拼接不同引擎位移。

## 交付与下一模块

精确 formulation/behavior 映射、基准报告、结果字段和已验证混合能力。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

