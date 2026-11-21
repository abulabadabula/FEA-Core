# 既有 Supabase projects 映射/回填方案（未执行）

本次没有远端连接信息，也没有核验远端 schema/RLS；没有对实际 Supabase 数据做迁移。M04 的 fea schema 与现有 public.projects 隔离，保留现有表和访问规则。

## 只读预检

由有权限的操作员在目标环境检查：public.projects 的字段/约束、project ID 类型、user_id 来源、auth 主体、成员/组织结构、外键、索引、RLS policies 和实际应用角色。先导出 schema、数据备份和行数/ID 清单，再在脱敏 disposable fixture 演练。

```sql
SELECT column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'projects'
ORDER BY ordinal_position;

SELECT policyname, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'public' AND tablename = 'projects';
```

未知类型、空 owner、重复 ID、遗失主体或组织归属不明确时，形成定位清单；不猜 owner，不改归属，不静默转换 UUID。

## 映射责任

| 来源 | 目标/原则 |
| --- | --- |
| 已核验身份主体 | M05 建立 users 身份映射；provider/issuer/subject 规则显式冻结 |
| 个人 owner | 每个 owner 建一个个人 tenant 和 owner membership；明确记录旧 user ID → backend user/tenant ID |
| public.projects.id | UUID 合法时原值写入 fea.projects.id；不生成新 project ID 替代 |
| 项目名称与 owner | 显式列映射，created_by 必须有同 tenant membership |
| 组织/共享项目 | 只有成员语义已核实才建立 project_memberships；不直接套个人映射 |
| FEA localStorage JSON | 不能从项目表假装恢复；经 M03 导入，再由 M06 发布 revision 或保存不完整草稿 |

迁移脚本要在实际 schema 已知后生成，提供每表来源/目标计数、ID/内容比较和冲突策略。保存确定映射账本，使重复执行幂等；不得只按显示名字关联用户/项目。

## 应用与恢复

在 disposable 数据库先执行迁移与权限测试，包含两用户多项目、不可读 ID、RLS、草稿和旧结果读取。通过后再按实际授权安排源/目标一致性窗口和备份，不在本模块自动写远端数据。保留 public.projects 直到调用方全部切换并验证，避免未设计的两套写入口。

需要回退时先切回原读写入口，保留新模型/映射用于差异核查；存在新写入后必须做有记录的补偿或 forward repair，不能 drop fea schema 假称无损回滚。完整 DB+artifact 恢复演练属于 M36。

本地 M04 已用“旧版 fea.projects + public.projects 哨兵表”的真实 PostgreSQL fixture 验证升级不改 ID/内容；该证据不代表已核验任何真实 Supabase 实例。
