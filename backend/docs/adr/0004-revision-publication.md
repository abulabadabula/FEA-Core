# ADR 0004：受控发布、冻结证据与逻辑删除

日期：2026-10-22；范围 M06。验收证据见 M06 implementation note。

1. API/SDK 使用相同应用服务、M05 AuthorizationService 与 M04 UoW/Repository。source profile 必须显式，M03 importer 是 frontend 输入的唯一规范化实现；canonical SI 输入复用 M02 load_canonical。
2. 草稿可不完整，正式 revision 要有完整结构契约。读取和发布保留精确 UTF-8 源字节；JSONB 是可查询投影，不代替源文。旧的无字节草稿通过内容匹配进入同一受控发布路径。
3. 草稿与分支各有强 ETag，发布锁定草稿并校验 base/head、内容与维度。revision 插入和 head CAS 同事务，默认回滚，提交后才返回成功；冲突不自动合并或删除编辑内容。
4. 映射/provenance/输入验证摘要放在 revision 的不可变 publication_metadata。它是当时发布证据；M07 的新验证报告不得修改此列。旧 revision 不补造历史检查结果。
5. 没有 M07/M08 就明确记录深层验证不可用和 analysis_ready=false。DeepValidator port 的隔离测试不是生产 M07，实现不创建假 solver、plan 或 job。
6. 用 deleted_at 逻辑删除项目/模型，保留 ID、正式版本与原文；所有子资源 RLS 要求父资源活跃。PostgreSQL 新行 SELECT 检查所需的写者删除标记可见性，配合应用活跃过滤；不放宽子资源读取，也不使用业务 owner/BYPASSRLS。物理清理/恢复由 M36 实施。
7. 项目列表只扩展当前主体在明确 tenant 的自身 membership 发现，不解除子资源 project scope。所有比较/历史游标/候选 base 同样授权，不仅检查 URL 项目。
8. 请求 source_document 使用 JSON 字符串，明确源文 10 MiB 与 HTTP envelope 12 MiB 上限；chunked body 在 JSON 反序列化前累计限制，避免只有 Content-Length 的旁路。

没有新增第三方依赖。真实数据库测试覆盖受限运行角色、双发布竞争、提交故障、旧库迁移和 authenticated HTTP；远端 Supabase、Linux、前端完整保存流程另列未验证。
