# 自有有限元内核：前后端补齐执行 Prompts

日期：2026-11-01。这是新版可执行工作计划，保存于仓库根目录`plans/native-completion-2026-11-01/`，与原`backend/prompts/`分开。

## 已确定的范围

- 全部后端有限元核心计算采用自有代码；可复用NumPy/SciPy等通用数学库。
- FEMaster不接入，原M31不执行。
- Pynite只保留现有接口与历史兼容资料；后续开发、测试、安装回放和CI不加载、不求解、不对比Pynite，不用其旧结果生成expected。
- 已有自有二维/三维梁壳、空间MPC、有效刚度/Timoshenko及本地advanced/inelastic内核继续复用；重点是补齐真实前后端闭环和未完成范围。

## 文件入口

- [总工作计划与里程碑](WORK_PLAN.md)
- [每步必读的公共执行Prompt](00-common.md)
- [原M00–M36映射与范围调整](MODULE_MAPPING.md)
- [执行状态、依赖与验收记录](EXECUTION_STATUS.md)
- [本轮及未来实施开发日志](development-log.md)
- [计划文件检查记录](VALIDATION.md)

共 **30份R主线/业务补齐Prompt + 8份X条件专题Prompt**。公共规则另列。新编号重新组织依赖，不与旧M编号一一对应，也不为了凑旧编号重复实现代码。

文件生成仅表示计划已写入。所有R初始为NOT_STARTED，X初始为NOT_SELECTED；这不否认旧模块已有实现，也不表示本次已经开发或测试了这些步骤。

## 如何使用

从R01开始，一次执行一个明确步骤/子阶段。可把下面一句作为下一轮指令：

> 请执行 plans/native-completion-2026-11-01/prompts/R01-native-baseline-capability.md，遵守同目录上一级00-common.md。核对现有代码后实际实施本步，写开发日志，结束时按原生测试政策验收并更新状态；仅完成本步。

后续说“继续下一步”时，应先读执行状态，按WORK_PLAN的默认里程碑队列选择依赖和工程输入已满足的下一项，不能仅按最小R编号猜顺序。R21–R24会在静力阶段先做相应子阶段，R30按所选里程碑多次执行；这不表示跳过R11–R20。复杂步骤拆A/B后，原步骤未齐仍标PARTIAL。

原prompt里Pynite/FEMaster步骤仅为历史，不可绕过本次用户已确定的政策。真实规范、标定、云环境或provider未提供时记录缺项，不为写满计划而编造参数。

## 分步索引

| Prompt | 阶段 | 前置编号 | 执行条件 |
| --- | --- | --- | --- |
| [R01 当前能力基线、原生引擎政策与状态校准](prompts/R01-native-baseline-capability.md) | A 基线 | 无 | 主线 |
| [R02 原生测试入口、夹具与无供应商运行基线](prompts/R02-native-only-validation.md) | A 基线 | R01 | 主线 |
| [R03 材料截面、可靠J与剪切参数的前后端输入](prompts/R03-section-material-units.md) | B 静力闭环 | R02 | 主线 |
| [R04 契约同步、能力驱动计划与可定位错误](prompts/R04-contracts-capabilities-errors.md) | B 静力闭环 | R02, R03 | 主线 |
| [R05 二维和三维原生梁静力完整闭环](prompts/R05-native-frame-static-e2e.md) | B 静力闭环 | R04 | 主线 |
| [R06 纯Area、板壳与梁壳静力前后端接入](prompts/R06-native-plane-shell-e2e.md) | B 静力闭环 | R04, R05 | 主线 |
| [R07 空间MPC、端区、有效刚度及楼层墙肢输入与结果](prompts/R07-connections-building-ui.md) | B 静力闭环 | R03, R04, R05, R06 | 主线 |
| [R08 有界结果索引、二进制传输与分块基础](prompts/R08-indexed-results-foundation.md) | C 结果基础 | R02, R05, R06 | 主线 |
| [R09 原生静力结果表、变形与内力/云图查看](prompts/R09-static-result-viewer.md) | C 结果基础 | R07, R08 | 主线 |
| [R10 二维与三维板墙兼容网格及显式开洞子集](prompts/R10-compatible-building-mesh.md) | B 静力闭环 | R04, R06, R07 | 主线 |
| [R11 质量与模态的正式计划、原生Worker和结果服务](prompts/R11-modal-production-backend.md) | D 动力生产化 | R04, R07, R08 | 主线 |
| [R12 质量源、模态设置与振型结果前端闭环](prompts/R12-modal-mass-ui.md) | D 动力生产化 | R09, R11 | 主线 |
| [R13 自有稀疏模态与工程规模资源验证](prompts/R13-sparse-modal-scale.md) | D 动力生产化 | R11, R12 | 主线 |
| [R14 反应谱、模态依赖与统计结果前后端闭环](prompts/R14-spectrum-production-ui.md) | D 动力生产化 | R11, R12 | 主线 |
| [R15 线性模态时程、分块与时间轴前后端闭环](prompts/R15-modal-history-production-ui.md) | D 动力生产化 | R08, R11, R12 | 主线 |
| [R16 自有空间EB二阶静力正式服务与前端](prompts/R16-pdelta-production-ui.md) | E 二阶与非线性 | R04, R07, R08 | 主线 |
| [R17 自有受拉或受压单向构件及状态迭代](prompts/R17-unilateral-native-members.md) | E 二阶与非线性 | R16 | 主线 |
| [R18 双线性端铰、循环静力与推覆生产接线](prompts/R18-hinges-pushover-production.md) | E 二阶与非线性 | R07, R08, R16 | 主线 |
| [R19 J2金属分层厚壳的正式输入、状态与结果](prompts/R19-layered-metal-shell-production.md) | E 二阶与非线性 | R06, R08, R18 | 主线 |
| [R20 材料非线性直接时程与真实动力结果](prompts/R20-nonlinear-history-production.md) | E 二阶与非线性 | R15, R18 | 主线 |
| [R21 异步查询、导出与可追溯报告](prompts/R21-async-export-reports.md) | F 平台与交付 | R08, R09 | 主线 |
| [R22 原生Windows/Linux安装、启动与运行边界](prompts/R22-native-install-runtime.md) | F 平台与交付 | R02, R05 | 主线 |
| [R23 可靠性、权限、并发与当前版本完整回归](prompts/R23-native-reliability-release-tests.md) | F 平台与交付 | R02, R08, R22 | 主线 |
| [R24 结果与依赖生命周期、备份恢复和迁移预演](prompts/R24-lifecycle-backup-recovery.md) | F 平台与交付 | R08, R22, R23 | 主线 |
| [R25 不依赖LLM的类型化工具网关与审阅入口](prompts/R25-typed-tools-gateway.md) | G 智能与工程业务 | R04, R05, R24 | 主线 |
| [R26 Agent编排、provider与前端对话闭环](prompts/R26-agent-provider-chat.md) | G 智能与工程业务 | R25 | 主线 |
| [R27 离散截面优化、原生候选任务与前端study](prompts/R27-discrete-section-study.md) | G 智能与工程业务 | R03, R05, R07, R21, R24 | 主线 |
| [R28 选定规范的确定性验算插件与设计结果](prompts/R28-design-check-plugin.md) | G 智能与工程业务 | R03, R05, R21 | 条件主线：选定规范、材料与合法资料后执行真实规则；不阻塞响应约束产品 |
| [R29 图纸校准、证据与模型提案前后端流水线](prompts/R29-drawing-evidence-model.md) | G 智能与工程业务 | R10, R25 | 主线 |
| [R30 按发布范围汇总原生前后端验收与交付](prompts/R30-milestone-release-gates.md) | F 平台与交付 | R01, R02, R05, R06, R07, R22, R23, R24 | 主线 |
| [X01 自有倾斜平面壳与复杂几何的选定扩展](prompts/X01-oblique-shell-geometry.md) | X 条件专题 | R06, R07, R10, R23 | 条件扩展：明确需要倾斜壳或新壳几何时选入 |
| [X02 自有几何二阶与材料非线性真正耦合](prompts/X02-geometry-material-coupling.md) | X 条件专题 | R16, R18, R23 | 条件扩展：产品明确要求材料与几何效应共同作用时选入 |
| [X03 有标定依据的自有RC材料与截面子集](prompts/X03-rc-constitutive-subset.md) | X 条件专题 | R18, R19 | 条件扩展：确认RC目标、材料模型及合法标定数据后执行 |
| [X04 连续截面尺寸优化与完整原生复核](prompts/X04-continuous-sizing.md) | X 条件专题 | R03, R27 | 条件扩展：离散选型完成且确需连续尺寸时选入 |
| [X05 形状参数、重网格与自有响应优化](prompts/X05-shape-optimization.md) | X 条件专题 | R10, R27 | 条件扩展：明确形状设计变量与约束后选入 |
| [X06 二维SIMP拓扑、灵敏度与重构复核](prompts/X06-simp-topology.md) | X 条件专题 | R06, R10, R27 | 条件扩展：明确二维设计域/目标后选入 |
| [X07 代理辅助筛选与真实原生最终验收](prompts/X07-surrogate-assisted-study.md) | X 条件专题 | R23, R27 | 条件扩展：已有足量授权候选数据且确有收益时选入 |
| [X08 目标云存储、部署与真实迁移验收](prompts/X08-target-cloud-storage-migration.md) | X 条件专题 | R21, R22, R23, R24 | 条件扩展：需要云发布且目标环境/账号与授权明确后选入 |
