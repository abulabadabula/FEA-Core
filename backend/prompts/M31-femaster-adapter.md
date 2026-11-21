# M31：FEMaster 外部引擎适配——代码生成提示词

阶段：P4可选；相对工作量：XL（不是工期承诺）。

前置模块：[M08](M08-solver-registry-plans.md)、[M11](M11-postprocessing-quality.md)、[M12](M12-artifact-storage.md)、[M14](M14-isolated-workers.md)、[M21](M21-analysis-meshing.md)、[M22](M22-mpc-connections.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

将 FEMaster 作为可选隔离外部引擎接入，按逐项验收解锁其能力，不影响纯 Python 默认运行。

## 代码归属

solvers/femaster_adapter/、infrastructure/processes/ 的共享接口、deploy/optional-engines/、tests/adapters/femaster/。

## 接口与数据责任

SolverAdapter 与固定 executable/version/binary hash；受控 input deck、entity mapping、输出 parser/格式版本；外部 C++ 进程不连接 DB。

## 实施步骤

1. 核实官方版本、输入/输出文档、许可证与第三方 notices；选定可重复安装/构建路径，记录 Windows/Linux 支持范围。
2. 首期只接入一个共同线弹性基准子集，完整实现 canonical→deck→execute→parse→normalized result；引擎存在不等于其全部功能可用。
3. 输入文件由服务端编码，names/path/include 受限；使用参数数组启动固定二进制，工作目录在 attempt 内，限制网络/权限/资源。
4. 复用 M14 子进程监护、取消、日志和预算，返回有版本的 provenance 与可定位错误；输出 parser 检测缺字段、截断和非有限值。
5. 随后按子阶段分别评估 eigen/buckling/solid/contact 等；每个特征要求公共 schema、荷载/约束/结果等价和独立基准，不能只增加一条 keyword。
6. 未装/失败时能力报告不可用，explicit 请求不能 silently fallback；默认 Python 后端仍可运行。

## 必须通过的验收

- 真实目标 binary 完整运行、结果解析并与独立解析/Pynite/native 共同子集比较。
- 非法路径/include/命令注入、超时、进程树取消、异常退出和半输出安全失败。
- 节点/单元 ID 重排仍映射正确，二进制或 parser 版本变更使计划/缓存不同。
- 没有 binary 时只通过 unit parser 测试不能算 adapter 验收完成。

## 范围边界

不把 FEMaster 描述为 Python 内核，不将官方全部能力自动发布，不修改用户环境的全局编译工具链。

## 交付与下一模块

固定版本/安装说明、deck/result fixture、解析/资源限制与实际能力矩阵。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

