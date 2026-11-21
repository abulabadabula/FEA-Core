# M22 Equal生产接线

日期：2026-10-27。状态：本子阶段 **READY_FOR_REVIEW**。M22整体保持 **PARTIAL**，非ACCEPTED；下一偏心XY diaphragm，再Body。

## 本子阶段

独立 `native-equal-2d` 引擎与 `equal_2d` 编译策略提供2D frame/truss基本静力Equal求解；服务默认allowlist空，旧 `equal_2d_offline` 仍不允许创建生产计划。新引擎必须实际通过9类独立轴向/EB数值、源荷载和真实adapter/M11归一化校准后才广告规则，不聚合不同引擎能力，不增加普通native/Pynite/plane的MPC能力。

Compiler保持原DOF/物理支座并仅产生映射与mpc plugin hash；数值层执行一次 `u=Tq+u0`。原有局部释放、稀疏LU、力与原成员恢复复用。`EqualExecutionRaw`（fea-equal-execution/1.0）绑定revision、plan、attempt、引擎与恢复版本，嵌入未认证的便携raw；不构造假的NativeRawData。共享M11先核对完整冻结绑定/实现/options，再独立积分K/f、检查仿射展开、约束动作、原系统平衡/虚功、物理反力和成员结果，然后产生标准Bundle及质量metadata。

新增 `constraint_force`/`constraint_moment` 全局节点字段，使用真实参与方程DOF的availability；物理支座反力仍仅显示原支座。lambda及独立方程/DOF保留在raw，分量查询/分页/鉴权复用既有接口。无数据库迁移或额外求解HTTP路由。新DTO已导出，普通无Equal payload省略空equal_data，旧已发布结果保留可读。

冻结plan、队列、心跳/取消、Windows Job Object、CPU/内存/BLAS/输出限制、发布fencing和最终验权使用现有生产路径。明确边界与请求见 [文档](../docs/equal-production.md)。没有更改Pynite engine、OS隔离、数值容差或发布授权规则。

## 已完成检查

- Equal专项88 passed，含41个新增生产契约、实际数值/归一化、非零u0、物理/约束mask、绑定/映射/向量/矩阵篡改、能力失败不得广告、声明工况预算、组合/包络与未知特性拒绝、实际CLI等测试。
- 完整普通1238 passed，console202.36秒、0失败/错误/跳过。初次collection因新增测试与plane同名中止，改名为 `test_equal_execution.py` 后完整通过。
- 真实PostgreSQL17.11新专项12 passed，console83.93秒：六组真实安装包Worker发布/幂等提交/原revision不变/查询分页与mask、机构失败不发布、最终撤权不发布，以及离线策略/Body/沉降冲突/派生组合拒绝。成功run `run-f09e02da92dd40d78d80a36b2cbd8b74` exit0/未超时/stopped/data removed。
- 188应用源Windows/Linux目标strict mypy通过，Linux仅静态；base31/full52非editable安装通过，188应用源与工作区字节相同，实际既有隔离native/Pynite数值/质量通过。67包lock未改，166schema/44HTTP路径/201TS已导出。
- 70前端测试、5 API示例和local profile构建通过。保留既有大chunk提示，未重构前端GUI。

最终138项真实PG专项通过（328收集/190 deselected，JUnit666.528秒），0失败/错误/跳过；覆盖Equal、M07、native/Pynite计划、全部既有Worker、plane/mesh与共享后处理。成功run `run-4ce4d8a2c637442c871a66334bb098e2`已停止/data清除，postgres进程0。六组安装包Windows隔离重放及六组安装包CLI归一化通过；不计作全数据库、实际browser或Linux隔离重跑。源树`sha256:7cc99b7920dbc498002ad83d42d5554f73f8b2f741ab23ddd13d5313ded12d9c`。最终证据集中在 [acceptance.json](../examples/equal-production/acceptance.json)。

## 发现与修正

首轮开发smoke发现新增约束字段未进入ResultField量纲/location映射，已补齐；局部变量重用导致的strict typing问题修复，实际独立校准后才注册能力。一个派生组合测试最初使用cases字段，改为既有terms契约。

首次真实PG为6通过/6失败（`run-97c33c1b032f4f61815d7d6cde4cc16a`，83.55秒）：六组正常模型已通过求解、发布、查询及独立期望，失败只在随后尝试读取已被成功Worker清除的工作目录。调整test-only观察包装，在真实execute结束后、正常清理前复制纯数据上下文和实际输出；未替换求解器或模拟正向结果。12项重跑通过，失败库与回执保留。

全套首次collection同名错误修复为唯一测试名。期间自动审批服务因用量限制未执行改名；用户继续后走正常审批恢复，无绕过检查。修正测试数据字段、采集时机和文件名，物理期望、数值容差及产品限制保持。

## 范围和下一步

M22整体PARTIAL：此生产阶段只验证Equal基本静力工况，不支持源/派生组合和包络、mesh/plane/shell/3D MPC；XY diaphragm/Body仍独立关闭。随后按计划实施含偏心XY diaphragm，并验证位置/RZ运动学和非法非共面输入，再Body。M25只有既有同余接口，无质量组装/模态声明。

3D继续PyniteFEA3.2.0，自有3D/M24按用户要求DEFERRED。G1/G2与Linux实际隔离、目标云/S3和其他模块历史未验范围保持；未commit/push/deploy。复用现有full环境，没有新增阶段venv。旧离线Equal/M21回执保留历史pin，未重新生成覆盖。
