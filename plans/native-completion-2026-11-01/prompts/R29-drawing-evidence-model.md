# R29：图纸校准、证据与模型提案前后端流水线

日期：2026-11-01。阶段：G 智能与工程业务。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R10](R10-compatible-building-mesh.md)、[R25](R25-typed-tools-gateway.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M07](../../../backend/prompts/M07-validation-compilation.md)、[M19](../../../backend/prompts/M19-model-proposals-templates.md)、[M21](../../../backend/prompts/M21-analysis-meshing.md)、[M29](../../../backend/prompts/M29-ai-orchestrator-tools.md)、[M33](../../../backend/prompts/M33-drawing-to-model.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/prompts/M33-drawing-to-model.md](../../../backend/prompts/M33-drawing-to-model.md)
- [frontend/src/features/plan-sheets](../../../frontend/src/features/plan-sheets)
- [frontend/src/app/store/slices/planSheetSlice.ts](../../../frontend/src/app/store/slices/planSheetSlice.ts)
- [backend/implementation-notes/M19.md](../../../backend/implementation-notes/M19.md)
- [frontend/AGENTS.md](../../../frontend/AGENTS.md)

## 本步目标

把现有PDF/storey建模与后端证据、校准和正式模型提案连接起来，先保证人工确认路径可用。

## 后端实施

- 上传/解析文件类型、大小、解压/路径/资源限制与私有存储；保存页、坐标、比例、楼层及来源证据。
- 区分图纸线/文字证据、结构候选、正式对象和FE网格；跨页/层的变换/重复/置信度可追溯。
- 通过M19生成typed proposal，应用后走原编译/网格/原生计划；低置信度和材料/荷载/支座等未知参数不自动猜。
- OCR/视觉provider是后续可配置扩展，外传由项目政策控制；证据保留/删除和备份引用完整。

## 前端实施

- 复用PDF、底图/楼层与对齐工具，比例/高程确认、候选选择/修正、证据回看和proposal审阅。
- 图纸交点不自动刚接、线宽不当截面；应用后可编辑/撤销并回查来源，手工确认路径无AI也可用。

## 必须通过的验收

- 已知比例/坐标/楼层的合成图纸独立几何期望，跨页平移旋转/重复对齐。
- 实际图纸证据→proposal→revision→自有求解闭环；缺比例/高程/设计参数明确阻断正式工程推断。
- 恶意文件/文本注入、跨项目访问、撤权、文件删除与模型引用保留。

## 范围与停止条件

- 不承诺任意图纸自动识别完整工程模型；OCR provider未配置不算OCR已验，R26非基本校准的必需依赖。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R29.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
