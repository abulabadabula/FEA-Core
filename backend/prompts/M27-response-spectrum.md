# M27：反应谱与模态组合——代码生成提示词

阶段：P3；相对工作量：XL（不是工期承诺）。

前置模块：[M11](M11-postprocessing-quality.md)、[M25](M25-mass-modal-analysis.md)。若当前功能需要未列入的特定单元/引擎，必须额外验证该能力已交付，不能仅依赖编号完成。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，然后实际实现下述范围。每个子阶段独立验收，未验证能力保持关闭。

## 任务目标

在经过验证的模态基础上实现反应谱分析与 SRSS/CQC 组合，保持统计峰值语义。

## 代码归属

solvers/dynamics/response_spectrum/、preprocessing/functions/、postprocessing/spectrum/、tests/numerical/spectrum/。

## 接口与数据责任

显式 spectrum ordinate 类型、单位、period、damping、interpolation/extrapolation、excitation scale；依赖确定 ModalCaseResult。

## 实施步骤

1. 检查函数周期递增、有限值、阻尼和谱类型；旧前端无量纲 ordinate×scale(m/s²)，不能额外乘 g。
2. 依据有来源的理论和独立基准实现模态响应与 SRSS，再实现 CQC 相关系数/近频率行为；固定公式版本与适用阻尼假设。
3. 实现方向组合和所需的规则性组合；对符号/同时发生性作明确定义，未支持的静力+谱组合返回限制。
4. 质量覆盖不足提供阈值/警告策略；截断模态/缺失质量修正若未实现不得假装已有。
5. 将谱峰值结果标为统计/组合峰值，禁止在一般结果界面报告为同一时刻静力平衡。
6. 接入工况 DAG、缓存、任务预算和统一结果 query；不同质量/mesh/revision 不能共享模态结果。

## 必须通过的验收

- 单自由度谱响应可独立计算；相互远离频率的 CQC 极限与 SRSS 合理一致。
- 近重根、零/小阻尼、错误谱单位和重复 g 转换有明确反例。
- 谱峰值不进入普通静力线性组合/平衡验收；控制来源和量纲可查。
- 参考实现/文献基准与误差依据留存，不从实现自身生成答案。

## 范围边界

不自动生成某国规范谱、不猜缺失阻尼/加速度单位、不把无符号峰值编成同时发生的向量。

## 交付与下一模块

公式/输入类型/假设说明、基准证据、谱结果 schema 和 UI/AI 解释标签。

提供实际代码、数学/契约说明、独立基准与运行证据、示例和 capability 更新；按公共提示词更新状态与 implementation note。数值理论或数据缺失时完成可独立验证部分并明确阻塞，不编造物理参数或参考答案。

