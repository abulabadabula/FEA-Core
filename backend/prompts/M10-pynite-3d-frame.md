# M10：Pynite 3D 框架适配器——代码生成提示词

阶段：P1；相对工作量：L（不是工期承诺）。

前置模块：[M03](M03-frontend-importers-sections.md)、[M07](M07-validation-compilation.md)、[M08](M08-solver-registry-plans.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

用固定版本 Pynite 提供真实 3D 框架静力能力，公共模型与结果不依赖 Pynite 对象结构。

## 代码归属

solvers/pynite_adapter/、tests/adapters/pynite/、tests/numerical/frame3d/、依赖 extras/lockfile。

## 接口与数据责任

完整实现统一 SolverAdapter；本模块负责旧数据到引擎的轴/单位/节点映射、原始结果提取与 adapter 元数据，M11 负责通用归一化规则。

## 实施步骤

1. 检查已锁定/可安装的官方 Pynite 版本及 API/许可证，记录实际支持路径；图形渲染不作为计算依赖。
2. 把 canonical materials/sections/nodes/frames/supports/cases/loads 映射到引擎；需要 J/G 的截面严格校验，固定局部轴、rotation、局部释放到上游的映射。
3. 先交付纯空间梁静力子集，再逐项增加已验证 truss/释放/均布荷载；上游内部自动分裂 physical member 时必须保存 source 与子单元映射。
4. 实例在单个 attempt 内创建/销毁，禁止复用可变全局 FEModel；禁止默认新增荷载组合或重复自重改变请求。
5. 提取 float64 位移、反力、内力、站点与坐标信息，不序列化整个库对象；adapter 异常转统一错误并保留安全诊断。
6. 使用真实引擎验证 capability；不支持 MPC、shell 或二阶的当前路径必须拒绝，相关后续模块独立解锁。

## 必须通过的验收

- 3D 轴杆、扭转圆杆、两个正交弯曲方向、旋转截面与独立解析解相符。
- 用非正方形截面识别 Iy/Iz 交换，用局部释放和全局荷载验证坐标映射。
- 同一进程顺序执行两个模型不串结果；不同工况/自重倍率不重复加载。
- 无法使用真实 Pynite 时明确集成未完成，fake adapter 测试不能开启能力。

## 范围边界

不直接把整个 Pynite 功能集发布，不实现自己不理解的上游私有 monkey patch，不在此模块加入 UI renderer。

## 交付与下一模块

精确上游版本、公开 API 映射、已验证子集/限制、数值对照结果和正常/失败 fixture。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

