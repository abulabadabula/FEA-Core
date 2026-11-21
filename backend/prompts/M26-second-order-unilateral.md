# M26：二阶与单向受力非线性——代码生成提示词

阶段：P3；相对工作量：XL（不是工期承诺）。

前置模块：[M10](M10-pynite-3d-frame.md)、[M11](M11-postprocessing-quality.md)、[M14](M14-isolated-workers.md)、[M22](M22-mpc-connections.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

提供已验证的 P-Delta 和受拉/受压单向构件分析，准确报告状态迭代与非收敛。

## 代码归属

solvers/pynite_adapter/second_order/ 或明确自有分析目录、domain/analysis/、postprocessing/nonlinear/、tests/numerical/second_order/。

## 接口与数据责任

区分 linear_static、p_delta、unilateral；计划记录荷载步、迭代策略、收敛量纲/阈值和 active states，结果含收敛历史及实际分析模式。

## 实施步骤

1. 先选择一个经版本核验的 Pynite 路径验证框架二阶，再单独扩展单向构件；不能将一般几何非线性与 P-Delta 混称。
2. 每个非线性荷载组合独立求解，状态初始化和增量历史明确，禁止把线性结果比例相加当二阶。
3. 实现荷载步/迭代上限、残差与位移等适用收敛准则、取消检查和日志限额；默认参数写入 plan。
4. 记录受拉/压状态切换、构件荷载与反力的处理；adapter 与上游实际版本行为要有回归证据。
5. 未收敛输出仅 diagnostic，正式 job 按质量规则失败；修复/再计算需要新计划，不自动降为线性。
6. 对 unsupported shell/MPC/material 组合拒绝；native 自有非线性若后续实现须独立 gate。

## 必须通过的验收

- 有独立参考的二阶放大框架、受拉/受压杆切换和线性极限通过。
- 状态在工况/attempt 之间不泄漏，改荷载步后结果及历史可追溯。
- 超迭代、失稳、循环状态切换和取消可诊断，不输出伪成功。
- 线性组合与非线性独立组合的反例能防止错误叠加。

## 范围边界

不承诺任意大变形/材料塑性/接触，不自动调低荷载或改支座以使收敛。

## 交付与下一模块

经验证模式/参数、收敛报告、失效反例及结果语义。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

