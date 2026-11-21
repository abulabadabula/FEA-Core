# M35：大型结果、时程分块与报告——代码生成提示词

阶段：P2/P3；相对工作量：L（不是工期承诺）。

前置模块：[M11](M11-postprocessing-quality.md)、[M12](M12-artifact-storage.md)、[M15](M15-rest-events-results.md)。特定高级能力的条件依赖在步骤中单独说明。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，核查依赖和授权后实际实现本模块。未确定的规范/工程参数不能凭空补齐。

## 任务目标

将 P1 小结果交付扩展到大模型/多工况/时程，并提供可追溯导出和报告。

## 代码归属

postprocessing/result_layouts/、application/result_queries/、infrastructure/artifacts/codecs/、application/reports/、前端结果解码最小扩展、tests/benchmarks/results/。

## 接口与数据责任

版本化 manifest 的 axes/chunks/dtype/coordinate/association/entity map/checksum；原始 float64 和可视化 float32 分开；异步 export/report artifact。

## 实施步骤

1. 先依据真实访问模式选择一种主要格式扩展，不同时堆 Arrow/Parquet/Zarr；第一步可提供受控二进制浏览器传输，第二步支持多维时程 chunk。
2. 为 case/entity/component/time/mode/mesh shard 建索引与切片上限，使用 range/streaming 和有界内存；manifest 不嵌永久签名 URL。
3. 实现 min/max/envelope 与降采样层级，注明 extrema 是否精确；不能在 decimation 后悄悄丢峰值仍报告精确极值。
4. 前端 Web Worker 解码、GPU float32、按结果版本缓存和取消过期查询；精确读数从原始 float64 查询，遵守 frontend/AGENTS.md。
5. 实现有资源限制的 CSV/VTK 等明确选定格式和 HTML/PDF 报告，导出任务走共享队列；报告包含模型/引擎版本、质量、单位、控制工况、证据与未覆盖验算。
6. 模态/时程功能仅在 M25/M28 已实现后接入真实验证；本模块基础查询不要求它们完成，不能用模拟数据宣称动力交付。

## 必须通过的验收

- 大型 synthetic 数组切片与原值相等且 memory bounded，损坏 chunk/错误映射被检测。
- 静力/模态/时程 association 与坐标/单位正确，mask 不丢失；降采样极值政策有反例。
- 越权下载、短链到期、撤销代理策略和缓存身份隔离通过。
- 导出数值与 API 一致；报告渲染检查无截断/乱码，缺字段/未验算不会隐去。

## 范围边界

不把 NPZ 整包下载解压当无限规模随机查询，不把所有结果 JSON 推到 SSE，不让 LLM 重写数值成为唯一来源。

## 交付与下一模块

实际格式/版本、manifest/query/export 契约、真实资源测量、浏览器/报告验证证据。

按公共提示词交付真实代码、配置/迁移、契约、例子和测试证据，并更新状态与 implementation note。条件缺失时保留已完成的独立部分，明确仍需输入及未发布的能力，不能用骨架或测试假数据冒充专题完成。

