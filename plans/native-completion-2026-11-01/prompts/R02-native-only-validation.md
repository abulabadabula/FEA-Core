# R02：原生测试入口、夹具与无供应商运行基线

日期：2026-11-01。阶段：A 基线。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R01](R01-native-baseline-capability.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M01](../../../backend/prompts/M01-project-foundation.md)、[M08](../../../backend/prompts/M08-solver-registry-plans.md)、[M10](../../../backend/prompts/M10-pynite-3d-frame.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/tests/conftest.py](../../../backend/tests/conftest.py)
- [backend/tests/integration/db](../../../backend/tests/integration/db)
- [backend/scripts/smoke_installed.py](../../../backend/scripts/smoke_installed.py)
- [backend/scripts/browser_acceptance.mjs](../../../backend/scripts/browser_acceptance.mjs)
- [backend/pyproject.toml](../../../backend/pyproject.toml)
- [.github](../../../.github)

## 本步目标

建立可复用的native-only开发/安装/测试入口，让以后每一步都能真实验证且完全不运行Pynite。

## 后端实施

- 检查collection、共享HTTP/registry夹具、smoke/replay、CLI和CI中隐含Pynite依赖；为共享场景提供真正的native夹具和独立expected。
- 在收集/导入前隔离vendor专属测试；保留旧文件与历史记录，生成明确的原生测试清单和排除理由，不用skip后的绿色宣称整个旧套件通过。
- 新测试进程、API/Worker及安装回放设置禁止vendor模块导入门禁；安装profile不请求pynite extra，原有可选依赖和接口保留。
- 复用一个可核验的原生运行环境，检查wheel与实际源文件、锁、迁移资产一致；阶段证据归档，成功临时库按安全规则清理，失败证据保留。

## 前端实施

- 把浏览器验收配置中的引擎allowlist改为相应已验证native集合；使用合成项目和新测试库，避免改动个人配置。
- 建立原生前端测试/构建入口，保留现有GUI回归；浏览器真实数值不得来自mock或旧Pynite结果。

## 必须通过的验收

- 实际native-2d/native-3d CLI、安装包、API/PG/Windows child与浏览器小模型通过，过程中vendor导入计数为零。
- 以无Pynite环境或进程级禁止导入验证，而非仅不在参数中写pynite。
- 输出本轮收集/选择/排除/通过/失败/未运行清单，Pynite历史专属项明确排除且不计入通过。
- CPU/内存/取消/进程树故障用例保持实际断言；已知偶发异常单列复现记录。

## 范围与停止条件

- 不得批量删除旧测试、执行Pynite对照或从其历史JSON生成expected；静态保留检查不启动引擎。
- 缺Linux/浏览器环境时明确未运行，不能用本地CLI替代相应验收。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R02.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
