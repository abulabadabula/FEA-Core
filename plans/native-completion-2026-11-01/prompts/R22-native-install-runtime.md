# R22：原生Windows/Linux安装、启动与运行边界

日期：2026-11-01。阶段：F 平台与交付。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R02](R02-native-only-validation.md)、[R05](R05-native-frame-static-e2e.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M01](../../../backend/prompts/M01-project-foundation.md)、[M14](../../../backend/prompts/M14-isolated-workers.md)、[M17](../../../backend/prompts/M17-local-cloud-deployment.md)、[M18](../../../backend/prompts/M18-observability-release-tests.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/docs/runtime.md](../../../backend/docs/runtime.md)
- [backend/docs/workers.md](../../../backend/docs/workers.md)
- [backend/src/fea_backend/runtime](../../../backend/src/fea_backend/runtime)
- [backend/src/fea_backend/workers/runner](../../../backend/src/fea_backend/workers/runner)
- [backend/deploy](../../../backend/deploy)
- [.github](../../../.github)

## 本步目标

提供同一原生后端的可重复本地安装和实际跨平台运行路径，不依赖Pynite或云账号。

## 后端实施

- 复用init/doctor/serve/worker/scheduler，明确进程角色、PostgreSQL、DATA_DIR、migration、引擎allowlist及版本检查。
- 基础原生wheel和干净环境安装；数据库凭据不传数值子进程，BLAS/并发/CPU/内存/输出限制与进程树终止真实生效。
- 分别实测Windows和Linux安装/关闭/恢复、取消/崩溃/OOM/超时及旧lease，修复实际缺口并记录平台差异。
- 版本滚动更新保留冻结计划语义；原生profile不安装/初始化vendor，不复制每阶段大虚拟环境。

## 前端实施

- 文档和现有连接界面显示实际API连接/可用引擎/运行问题；VITE仅公开配置，不向浏览器泄露服务凭据。
- 前端静态部署与后端常驻服务地址分开说明，常驻本地环境和测试临时集群不能混称。

## 必须通过的验收

- 原生无vendor干净安装、doctor、迁移和实际job执行/恢复；安装源码与wheel逐字节核对。
- 两个平台各有真实进程树/资源/取消与最小浏览器或SDK闭环；Linux静态mypy不能代替Linux执行。
- 启动/重启、scheduler互斥、旧版本不可用拒绝、日志脱敏与端口/路径限制。

## 范围与停止条件

- 未获得Linux环境可先交Windows子阶段并明确PARTIAL，不能把跨平台步骤标全完成。
- 真实云部署/目标账号切换另见X08，不在本步擅自部署生产。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R22.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
