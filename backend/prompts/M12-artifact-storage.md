# M12：本地与云端结果文件存储——代码生成提示词

阶段：P1；相对工作量：M（不是工期承诺）。

前置模块：[M02](M02-domain-contracts-units.md)、[M04](M04-database-repositories.md)、[M05](M05-identity-authorization.md)。

请先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)，检查真实前置交付，然后实际实现本模块。已有代码与用户修改优先保留。

## 任务目标

实现统一私有 artifact 存储，兼容本地文件与所选云对象存储，支持完整性、鉴权和流式读取。

## 代码归属

application/ports/artifacts/、infrastructure/artifacts/、infrastructure/db/artifacts/、tests/integration/artifacts/。

## 接口与数据责任

ArtifactStore 的 put_new/open_range/head/delete 等最小 ports；artifact ID 与 storage key 分离，元数据含 tenant/project/job/attempt、format、length、checksum 和生命周期状态。

## 实施步骤

1. 先实现本地存储并规范 DATA_DIR、任务目录与安全路径解析，再实现一个经测试的云存储 adapter；不假设所有 S3 兼容服务行为完全一致。
2. 写入新 key 和校验和，禁止覆盖已经发布的数据；本地用安全临时写入/rename，云端按对象完成校验，不假设跨对象原子 rename。
3. 实现受限 metadata repository 与授权下载解析；客户端不能传任意路径或 URL，拒绝 traversal/symlink escape 等风险。
4. 支持流式/Range、content type、ETag/checksum 和短期签名策略；要求即时撤销的场景用鉴权代理。
5. 支持服务端生成的 NPY/NPZ float 数组，禁 object arrays/pickle；限制解码/压缩炸弹及大小。
6. 实现未发布 attempt 的标记/枚举和幂等清理接口，具体保留/引用策略由 M36；测试云权限与 expiry 的实际行为。

## 必须通过的验收

- 本地与目标云 adapter 的同一契约测试通过；中断上传无可见正式 artifact。
- 访问其他租户 ID、任意 storage key、路径穿越/软链接逃逸被拒绝。
- 大文件读取为有界内存，Range 内容及 hash 正确；损坏文件不能发布。
- 签名过期/撤销语义有真实测试或明确未验证项，私有 bucket 不可匿名列出。

## 范围边界

不把整个对象读入 API 内存、不把签名 URL 永久存进 manifest、不进行无引用检查的递归删除。

## 交付与下一模块

存储 ports、配置/权限示例、契约测试和 Worker 原子发布所需完整性接口。

按公共提示词提供代码、必要配置/迁移/锁文件、测试与示例，更新 implementation-status 和本模块 implementation note。明确已运行/未运行验证及部分完成范围，不把 mock、文档或关闭的功能标为真实能力。

