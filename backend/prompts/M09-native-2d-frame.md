# M09：自有 2D 桁架和梁静力内核——代码生成提示词

阶段：P1；相对工作量：XL（不是工期承诺）。

前置模块：[M07](M07-validation-compilation.md)、[M08](M08-solver-registry-plans.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

实现可独立运行的 NumPy/SciPy 2D 桁架与 Euler–Bernoulli 梁线弹性静力内核，并通过统一 adapter 接入。

## 代码归属

solvers/native/elements/、solvers/native/assembly/、solvers/native/linear_static/、tests/numerical/frame2d/、examples/canonical/。

## 接口与数据责任

消费 AnalysisModel/Plan，产生 RawResult 与引擎级 mapping；共享 ResultBundle/manifest 由 M11 统一。保留原始 K/f、边界与端力恢复所需数据。

## 实施步骤

1. 先实现 2D truss，再实现 frame2d；固定节点顺序、局部轴、自由度顺序、矩阵与正号约定，并写公式/来源说明。
2. 实现局部到全局转换、COO 组装与 CSR/CSC 求解、非零支座位移消元、反力恢复；不默认 dense，不显式求逆。
3. 支持首期节点力/力矩、全局/局部均布杆荷载及明确自重；一致等效节点力与内力恢复同时实现。
4. 端释放使用静力凝聚且处理等效荷载和恢复；不合法释放/零刚度内部机制明确失败，必要时先限制为已验证旋转释放。
5. 实现同 K 多工况右端求解和可证明有效的分解复用；非线性请求必须拒绝。位移插值/内力采样包含分布荷载贡献，不能仅线性插值节点位移。
6. 把残差、平衡、能量适用检查与 instability 诊断交给统一质量协议；注册实际通过验证的能力。

## 必须通过的验收

- 轴杆 u=PL/EA、悬臂梁端位移 PL³/(3EI)、简支均布梁反力/弯矩/挠度与独立解析值匹配，容差有依据。
- 旋转整个模型保持标量能量和变换后位移一致；非零支座位移、释放梁、局部/全局均布荷载通过。
- 没有支座、零长度、释放机构和非有限输出均失败，不能产生合格零结果。
- 多工况结果与分别计算一致，输入改变使缓存失效；内核不连接数据库。

## 范围边界

不实现通用非线性、3D 梁、shell 或用很小刚度修复机构。

## 交付与下一模块

可计算的 native adapter、解析基准误差表、端力/采样约定、最小 Python 调用例子。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

