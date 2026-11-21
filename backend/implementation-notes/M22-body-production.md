# M22 Body二维生产接线

日期：2026-10-28。状态：本子阶段 **READY_FOR_REVIEW**；M22整体 **PARTIAL**，非ACCEPTED。

显式native-body-2d/body_rigid_2d接入冻结revision/plan、BodyExecutionRaw、安装包Windows隔离Worker、独立共享M11质量与原子发布。完整保留Body从节点转角相等、原DOF/非零u0、物理支座与约束力矩、局部释放内部转角恢复；未使用楼板约束替代Body。默认allowlist为空，三维生产编译明确拒绝。见[契约](../docs/body-production.md)。

1443完整普通（JUnit233.736秒）+186真实PG17.11专项（JUnit958.256秒）+70前端+5API示例/local构建全部通过，0失败/错误/跳过；376收集/190明确deselected，browser未收集。

- 45个新增普通测试通过：12类独立解析与实际归一化，物理/约束mask、锁定转角、冻结/请求/向量/矩阵/映射篡改、声明工况/字段预算、离线策略、混用/组合/包络/未知选项拒绝、校准失败不得广告、真实CLI和三维生产编译关闭。
- 最终186项真实PG覆盖新17项Body生产与旧Body编译门控、楼板/Equal/native/Pynite/M07/Worker/plane/mesh/共享质量；十类实际发布、幂等提交、原revision不变、字段投影/分页与跨租户拒绝、机构失败无结果、最终fence撤权无结果，以及离线/缺参考/支座冲突/组合和三维生产拒绝。成功run `run-3b8d04e85bf841cca228a01306087941` exit0/未超时/stopped/data removed。不是完整数据库或实际browser重跑。
- 十组成功数据库上下文、raw/fields/header和发布观察，随后由安装包Windows隔离runner重放及安装CLI归一化，均通过；[数据](../examples/body-production/README.md)与[回执](../examples/body-production/acceptance.json)保存原向量/矩阵、实际plan/attempt及文件hash。重放不重提旧数据库任务。
- 208源Windows/Linux目标strict mypy、Ruff332文件、190schema/44路径/225TS、67包锁和base31/full52非editable安装通过，208源与工作区字节相同。Linux仅静态。基础安装也通过Body独立12模型注册校准，无可选SDK/Pynite依赖；既有native/Pynite隔离及质量smoke通过。
- 70前端、5HTTP示例及local构建通过，保留既有chunk-size提示；无前端GUI重构或新增依赖/迁移。

## 开发中发现与修正

校准辅助函数补齐strict类型；测试模板中body_rigid_2d_offline并不存在，实际离线策略为body_rigid_offline。首轮联合专项196通过/1失败，修正后45项新生产专项全过。首轮真实PG16通过/1失败同为该测试标签，十类真实发布及其他边界均通过；失败run `run-518b66127f4e4502a5a577acd486e138`的数据和回执保留。修正后单项真实库通过（run `run-5dba2176b8bb4728b430e83938d8098b`，1通过/16明确未选，9.92秒），最终完整专项重新覆盖全部17项。未放宽产品策略、冻结hash、数值容差或物理期望。

源树`sha256:373eba8e776a7db200821f3796d6d6193adf832d806e0b5df7f6d8242fbae879`；Pynite engine仍`sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。Shared post implementation pin及新raw分派有变化，旧已发布结果继续读取；旧冻结计划重新执行需要当前实现的新计划，历史Equal/楼板/Body离线回执保留原pin。

三维Body/Pynite、plane/shell/solid连接、重叠/混用组、源/派生组合和包络仍关闭。M22首期二维线性MPC三类均可审阅，整体PARTIAL；后续继续核对剩余连接运动学与adapter组合边界。3D仍PyniteFEA3.2.0，自有M24延期；G1/G2、实际Linux隔离、云/S3及大型模型等未验边界保持。复用既有环境，无新阶段venv或commit/push/deploy。
