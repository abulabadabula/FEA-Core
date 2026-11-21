# R08：有界结果索引、二进制传输与分块基础

日期：2026-11-01。阶段：C 结果基础。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R02](R02-native-only-validation.md)、[R05](R05-native-frame-static-e2e.md)、[R06](R06-native-plane-shell-e2e.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M12](../../../backend/prompts/M12-artifact-storage.md)、[M13](../../../backend/prompts/M13-durable-jobs.md)、[M15](../../../backend/prompts/M15-rest-events-results.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)、[M36](../../../backend/prompts/M36-lifecycle-recovery.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/infrastructure/artifacts](../../../backend/src/fea_backend/infrastructure/artifacts)
- [backend/src/fea_backend/application/result_queries](../../../backend/src/fea_backend/application/result_queries)
- [backend/src/fea_backend/api/results.py](../../../backend/src/fea_backend/api/results.py)
- [backend/docs/artifacts.md](../../../backend/docs/artifacts.md)
- [frontend/src/lib/backend](../../../frontend/src/lib/backend)

## 本步目标

先用真实静力结果建立可扩展的索引/分块/查询基础，供后续模态、时程和导出复用。

## 后端实施

- 依据真实访问模式选一种主要服务端数组/分块格式并写ADR；选择依据含依赖、平台、读写和有界内存，不同时堆多种格式。
- 实现result/case/entity/component/station/mesh范围索引、块清单、checksum、版本和availability；为mode/time/step定义可扩展索引语义。
- 流式写入、查询大小与解码预算、私有Range/鉴权；成功后原子发布manifest，未发布块不能被查询。
- 已有小静力JSON结果兼容读取，新增块引用进入GC/备份清单，禁止pickle/object arrays和永久签名URL。

## 前端实施

- 为既有结果客户端增加有界二进制/分页解码、AbortController和result版本缓存，后台解码按需要用Web Worker。
- 保持准确读数来自原始float64；GPU/显示缓存转换不得改写工程值。

## 必须通过的验收

- 实际静力梁/壳字段经块读写与旧原值逐分量一致；边界切片、空/缺失分量和不规则source/FE映射正确。
- 篡改/截断/超限、撤权、写文件后DB失败及取消均不暴露未发布结果。
- 记录峰值内存、响应/输出字节与测试模型；不把小样本当大型性能承诺。

## 范围与停止条件

- 本步必须消费已有实际静力结果，不能只提交格式schema或假chunk；生产动态结果由R11以后接入。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R08.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
