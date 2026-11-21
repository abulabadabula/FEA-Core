# 后端模块代码生成提示词索引

2026-11-02：当前实施使用 [新版 R/X 工作计划](../plans/native-completion-2026-11-01/WORK_PLAN.md)。当前能力见 [R01 矩阵](../plans/native-completion-2026-11-01/implementation-notes/R01.md)：自有三维、空间 MPC、有效刚度/Timoshenko 已有相应静力生产子集；advanced/inelastic 为本地数值子集。Pynite 接口冻结，FEMaster/M31 排除。以下原 M prompts 和日期记录是历史资料，不能重新启用供应商路线。

M23 当前进展（2026-10-28）：自有矩形 MITC4 与兼容空间梁静力子阶段已接线，
精确范围/验收见 [M23 note](implementation-notes/M23.md)；M23 整体 PARTIAL，
不把 Shell-Thin/Membrane/Plate-Thin 或一般曲壳自动映射为同一种单元。

M24 当前执行范围（2026-10-28）：已按本对话要求恢复，自有空间 EB 静力引擎
`native-3d` 及后端接线见 [M24 note](implementation-notes/M24.md)。Timoshenko
仅单元刚度已验，完整生产子阶段待续，M24 为 PARTIAL；其余模块不在本对话范围。
以下 M24 延期描述是此前阶段记录。

日期：2026-10-22。共 37 个模块提示词，另有 1 份公共提示词。所有文件均为后续代码实施指令，不代表模块已经实现。

2026-10-28实施更新：M22整体PARTIAL；二维Equal/XY diaphragm/Body与连接发现/既有adapter边界子阶段READY_FOR_REVIEW。1475普通通过、196项PG跨两轮覆盖；下一M23明确板壳formulation评估/ADR，空间MPC及未验壳/实体连接保持关闭。3D仍Pynite，自有M24延期。见[连接note](implementation-notes/M22-connections.md)与[状态表](implementation-status.md)。

先读 [开发计划](DevelopmentPlan.md)，再按依赖选择模块。每次模块执行必须读取 [公共提示词](prompts/00-common.md)、[Architecture.md](Architecture.md) 与 [Agent.md](Agent.md)。单个模块文件包含目标、代码归属、接口责任、实施步骤、必须通过的验收、范围边界及交付要求。

## 使用约定

- 能访问仓库的编码助手：可直接复制某个模块文件的完整内容；它会按要求读取公共规范。
- 不能访问仓库的工具：必须一并提供公共规范、所需源码/契约和模块内容。缺失上下文时不能声称已完成集成。
- 模块编号不是严格执行顺序；P1 发布前要完成 M36，M35 分静态/动力阶段实施。
- 每次聚焦一个模块或明确子阶段，不把 37 个提示词一次性拼成“生成全后端”。
- 本轮只创建计划与提示词；真正实施时才建立 implementation-status 和实现 note。

## 全部提示词

| 模块 | 生成范围 | 阶段 | 前置模块 | 相对工作量 |
| --- | --- | --- | --- | --- |
| [M00](prompts/M00-inventory-decisions.md) | 已有代码盘点与架构决策 | P0 | 无 | S |
| [M01](prompts/M01-project-foundation.md) | Python 工程、配置与基础 CLI | P0 | M00 | M |
| [M02](prompts/M02-domain-contracts-units.md) | 领域模型、单位与版本化契约 | P0 | M01 | L |
| [M03](prompts/M03-frontend-importers-sections.md) | 前端导入器与材料截面库 | P0 | M02 | L |
| [M04](prompts/M04-database-repositories.md) | 数据库、迁移与 Repository | P1 | M02 | L |
| [M05](prompts/M05-identity-authorization.md) | 身份、租户、项目权限与 RLS | P1 | M04 | L |
| [M06](prompts/M06-projects-model-revisions.md) | 项目、模型与不可变版本 | P1 | M03, M04, M05 | L |
| [M07](prompts/M07-validation-compilation.md) | 模型验证与分析模型编译 | P1 | M02, M03 | L |
| [M08](prompts/M08-solver-registry-plans.md) | 求解器注册、能力与分析计划 | P1 | M02, M07 | M |
| [M09](prompts/M09-native-2d-frame.md) | 自有 2D 桁架和梁静力内核 | P1 | M07, M08 | XL |
| [M10](prompts/M10-pynite-3d-frame.md) | Pynite 3D 框架适配器 | P1 | M03, M07, M08 | L |
| [M11](prompts/M11-postprocessing-quality.md) | 统一后处理、组合与数值质量 | P1 | M09, M10 | L |
| [M12](prompts/M12-artifact-storage.md) | 本地与云端结果文件存储 | P1 | M02, M04, M05 | M |
| [M13](prompts/M13-durable-jobs.md) | 持久任务、租约与预算调度 | P1 | M04, M05, M06, M08 | XL |
| [M14](prompts/M14-isolated-workers.md) | 计算 Worker、隔离与原子发布 | P1 | M11, M12, M13 | XL |
| [M15](prompts/M15-rest-events-results.md) | REST API、SSE 与结果查询 | P1 | M06, M08, M12, M13, M14 | L |
| [M16](prompts/M16-sdk-frontend-integration.md) | Python SDK 与前端最小集成 | P1 | M15 | L |
| [M17](prompts/M17-local-cloud-deployment.md) | 本地安装、云部署与运行 CLI | P1 | M01, M05, M14, M15, M16 | L |
| [M18](prompts/M18-observability-release-tests.md) | 可观测性、安全及发布验证 | P1及持续 | M15, M17 | L |
| [M19](prompts/M19-model-proposals-templates.md) | 模型命令、提案与参数化建模 | P2 | M06, M07, M15 | L |
| [M20](prompts/M20-plane-continuum-elements.md) | 2D 平面应力和应变单元 | P2 | M09, M11 | XL |
| [M21](prompts/M21-analysis-meshing.md) | 分析网格与结构对象映射 | P2 | M07, M12, M20 | XL |
| [M22](prompts/M22-mpc-connections.md) | 多点约束与混合结构连接 | P2 | M07, M09, M11 | XL |
| [M23](prompts/M23-shell-elements.md) | 板壳单元与梁壳混合分析 | P2 | M10, M11, M21, M22 | XL |
| [M24](prompts/M24-native-3d-timoshenko.md) | 自有 3D 梁与 Timoshenko 扩展 | P2/P3可选 | M09, M10, M11, M22 | XL |
| [M25](prompts/M25-mass-modal-analysis.md) | 质量源、质量矩阵与模态 | P3 | M09, M10, M11, M22 | XL |
| [M26](prompts/M26-second-order-unilateral.md) | 二阶与单向受力非线性 | P3 | M10, M11, M14, M22 | XL |
| [M27](prompts/M27-response-spectrum.md) | 反应谱与模态组合 | P3 | M11, M25 | XL |
| [M28](prompts/M28-modal-time-history.md) | 线性模态时程 | P3 | M11, M25 | XL |
| [M29](prompts/M29-ai-orchestrator-tools.md) | AI 编排、工具网关与证据 | P2/P3 | M15, M16, M19 | L |
| [M30](prompts/M30-section-optimization.md) | 截面选型与尺寸优化 | P3 | M11, M13, M14, M19 | XL |
| [M31](prompts/M31-femaster-adapter.md) | FEMaster 外部引擎适配 | P4可选 | M08, M11, M12, M14, M21, M22 | XL |
| [M32](prompts/M32-design-check-plugins.md) | 规范验算插件与设计指标 | P4专题 | M02, M03, M11, M15 | XL |
| [M33](prompts/M33-drawing-to-model.md) | 图纸证据到结构模型 | P4专题 | M19, M21, M29 | XL |
| [M34](prompts/M34-shape-topology-surrogates.md) | 形状、拓扑及代理优化 | P4专题 | M20, M21, M30 | XL |
| [M35](prompts/M35-large-results-reports.md) | 大型结果、时程分块与报告 | P2/P3 | M11, M12, M15 | L |
| [M36](prompts/M36-lifecycle-recovery.md) | 数据生命周期、备份与恢复 | P1及持续 | M06, M12, M13, M17, M18 | L |

S/M/L/XL 的含义与阶段 Gate 见开发计划；它们不构成日历工期承诺。

## 推荐启动路径

首期：

```text
M00 → M01 → M02 → M03
M04 → M05 → M06
M07 → M08 → M09 → M10 → M11
M12 → M13 → M14 → M15
M16 → M17 → M18 → M36 → G1 发布验收
```

后续按面单元/建模、动力/二阶、优化和专项依赖推进，见 [开发计划](DevelopmentPlan.md)。

## 建议使用的简短指令

```text
请读取 backend/prompts/00-common.md、
backend/DevelopmentPlan.md 和指定的模块提示词文件，
检查前置交付后实际实现该模块，执行适用验证并保存实现说明。
只实现本模块及必要最小集成；不要以 mock、空骨架或未运行测试宣称完成。
```

将“指定的模块提示词文件”替换为本表具体路径。首次建议从 M00 开始。

## 复杂模块的子阶段

| 模块 | 建议内部顺序 |
| --- | --- |
| M09 | 2D 桁架 → 梁 → 均布荷载/释放 → 多工况/回归 |
| M13 | 幂等入队 → 租约认领 → 恢复取消 → 公平/预算 |
| M14 | 单 attempt 求解 → 资源/取消 → 完整文件 → 原子发布/故障 |
| M20 | CST → Q4 → patch test/收敛 → 混合 DOF |
| M21 | 显式网格验证 → 简单区域生成 → 公共边/梁连接 → 复杂域选做 |
| M22 | Equal → XY diaphragm → Body → 混合连接/恢复 |
| M23 | 选定 formulation → 荷载/恢复 → 网格基准 → 梁壳连接 |
| M24 | 自有 3D Euler–Bernoulli → Timoshenko 子集 |
| M25 | 质量来源 → M 矩阵/约束 → 特征值 → 模态质量/解释 |
| M29 | 类型化工具 → 只读 → 提案 → 授权求解 → 优化工具 |
| M30 | 小目录枚举 → 候选任务/预算 → 最终复核 → 连续尺寸 |
| M31 | 固定二进制 → 单静力子集 → parser/隔离 → 逐项高级能力 |
| M32 | 规则插件框架 → 明确规范与资料 → 单规则 → 完整覆盖声明 |
| M33 | 证据/标定 → 人工确认 → 识别 provider → 模型提案 |
| M34 | A 形状 → B 独立拓扑基准 → C 代理筛选，各自验收 |
| M35 | 静态大数组 → 切片/解码 → 报告 → 动力分块/播放 |
| M36 | 逻辑删除/引用 → GC dry-run → 备份 → 隔离恢复演练 |

拆分只用于管理复杂度，不改变模块原定范围。只完成一个子阶段时应明确 PARTIAL 和剩余工作；不能把其余阶段从完成定义中悄悄删去。

# M23 后续记录（2026-10-29）

Membrane、Plate-Thin、Shell-Thin 在独立矩形 formulation 下继续实现，实际范围与
证据见 [M23 后续说明](implementation-notes/M23-surfaces.md)。不因此启动其他模块；
原提示词保留，前端、数据库业务和高级分析不在本对话变更范围。

# M23 几何后续（2026-10-29）

当前新增 CST/Membrane 与一般凸平面 Q4/MITC4；三角弯曲、非矩形 Adini、
任意斜面和高级分析仍独立验收。见[后续实现说明](implementation-notes/M23-planar.md)。

