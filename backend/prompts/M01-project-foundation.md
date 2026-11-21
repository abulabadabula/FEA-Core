# M01：Python 工程、配置与基础 CLI——代码生成提示词

阶段：P0；相对工作量：M（不是工期承诺）。

前置模块：[M00](./M00-inventory-decisions.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。建立可安装、可测试、在 Windows/Linux 运行的 Python 后端工程骨架，生产入口保持轻量且不假装具备未实现求解能力。

## 代码归属

backend/pyproject.toml、真实依赖 lockfile、src/fea_backend/__init__.py、config.py、cli.py、api/app.py、tests/、.env.example、README.md。

## 接口与数据责任

统一配置模型、错误基类、结构化日志上下文和应用工厂；配置区分 local/local-team/cloud。公共领域 DTO 在 M02 定义，身份在 M05 实现。

## 实施步骤

1. 选取经过环境和依赖兼容性验证的 Python minor；建立 src 布局、构建配置和最小依赖。可选引擎/报告/AI 依赖用 extras 分离。
2. 实现类型化配置加载、范围校验、秘密脱敏；local 默认 loopback，生产缺关键配置明确失败。不可将无 Supabase 配置视为后端不能启动。
3. 建立 application factory、存活/就绪接口骨架和 CLI doctor。就绪检查只报告当前真实依赖，不伪造 DB/solver healthy；不在 import 时连网或计算。
4. 配置静态检查、类型检查和 pytest 基础；建立 Windows/Linux CI 的可执行初稿。选择工具后写真实命令，不把本文示意命令原样写成不存在的脚本。
5. 实现可测试的生命周期关闭钩子和配置注入。CLI 后续 serve/worker/scheduler/init 子命令可延后到 M17，未完成子命令明确报不可用。
6. 更新安装说明、依赖和锁文件；先保证最小包安装与离线导入，再保留 NumPy/SciPy 版本证据。

## 必须通过的验收

- 干净环境安装、导入包、加载示例配置和运行基础检查通过；缺关键配置给稳定错误。
- 配置日志不泄露 DATABASE_URL 密码或 token；同一进程可以构造多个独立 app 实例。
- 可选 Pynite/FEMaster/AI 未安装时基础服务正常，能力为不可用而非 import 崩溃。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不创建假求解接口，不引入 Redis/Kubernetes，不用应用启动时自动迁移真实生产库。

## 交付与下一模块

实际安装/验证命令、Python 与依赖版本、配置字段和 CLI 扩展位置。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

