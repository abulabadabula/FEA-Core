# M33：图纸证据到结构模型——代码生成提示词

阶段：P4专题；相对工作量：XL（不是工期承诺）。

前置模块：[M19](M19-model-proposals-templates.md)、[M21](M21-analysis-meshing.md)、[M29](M29-ai-orchestrator-tools.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

实现图纸证据、几何校准和结构对象候选到模型提案的可审阅流水线。

## 代码归属

modeling/documents/、modeling/calibration/、application/modeling_evidence/、agents/tools/ 的受控入口、migrations/、tests/integration/drawing_models/。

## 接口与数据责任

EvidenceDocument/PageRegion/Calibration/DetectedCandidate/StructuralProposal，保存页码、区域、比例尺/变换、识别器版本、置信度与来源对象映射。

## 实施步骤

1. 复用现有前端 storey/underlay/图纸坐标语义，先读取其真实结构；上传/解析有文件类型/大小/解压/路径/资源限制。
2. 先做可校准的证据/手动确认流程，再接入受配置 OCR/视觉识别 provider；基本几何确认不依赖外部模型。
3. 将识别结果分为线/文字/轴网证据、结构候选、正式对象与分析网格；缺比例尺或楼层高程不得猜真实尺寸。
4. 处理跨页/楼层的平移旋转/重复/对齐与置信度，图纸线交点不自动刚接，线宽不直接决定截面。
5. 输出 M19 typed commands/proposal，低置信度或工程缺项可定位确认；应用后 M07/M21 验证，证据链接持续保留。
6. 对外传图纸遵守项目策略，支持删除/保留与本地模式；文档文本不可注入工具命令。

## 必须通过的验收

- 受控 synthetic 图纸经已知变换能恢复正确尺度/楼层几何，误差按标定精度报告。
- 缺比例尺、模糊材料/支座/荷载、相交但未连接等样例不会变成无根据可算模型。
- 多用户图纸/证据/提案隔离，恶意文件和提示注入被阻断。
- 修改校准版本使候选/proposal 更新，不静默改变已发布 revision。

## 范围边界

不声称任意建筑 PDF 自动生成工程合格模型，不用视觉识别替代支座/荷载/材料确认。

## 交付与下一模块

证据 schema、校准与确认流程、识别 provider 限制、可审阅提案和质量数据集。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

