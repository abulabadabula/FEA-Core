# 复用现有本地安装：一键启动和停止

这两个根目录脚本专用于本机已存在的 `backend/.fea-data/manual-test/` 安装，不创建、清空、重置或自动迁移数据库，也不修改已有 `.env.local`。2026-11-08 已通过 Windows PowerShell 5 和 PowerShell 7 只读预检；本次未实际启动服务。

## 启动

在 PowerShell 中：

```powershell
cd C:\Users\CSEen\Downloads\Code\Test-PDF-main
.\Start-Local.ps1 -OpenBrowser -CopyToken
```

脚本启动现有 PostgreSQL 集群、API、Worker、Scheduler 和 Vite，等待 API 就绪检查及前端 HTTP 成功，然后打开 `http://127.0.0.1:5173/login`。Tenant ID 预填；将剪贴板中的令牌粘贴到 Access token，点击 Connect。

`-OpenBrowser` 和 `-CopyToken` 均为可选项。不加这两个选项时，只启动应用，不打开浏览器或复制凭据。令牌不会打印到终端、URL 或写入前端环境变量。

`-CopyToken` 在就绪成功后执行；若启动失败，剪贴板不会因此更新。也可以独立复制现有有效凭据：

```powershell
.\Copy-LocalToken.ps1
```

复制令牌不要求服务已启动，也不会修复数据库或应用就绪问题。粘贴到登录页的 Access token 字段即可，不要把令牌发到聊天或提交到 Git。

启动器会核对记录 PID 对应的命令，复用仍在运行的本项目服务；不会杀掉占用端口的其他程序。上次正常停止留下的 `serve.stop`、`worker.stop`、`scheduler.stop` 会在启动相应服务前清除。

## 停止

```powershell
.\Stop-Local.ps1
```

通过停止标记请求后端有序退出，停止本脚本记录的前端，确认后端进程退出后停止专用 PostgreSQL。不会删除浏览器模型、数据库、配置、账号或结果文件。PID 被其他进程复用时不会停止该进程。

## 仅检查，不启动

```powershell
.\Start-Local.ps1 -Check
.\Stop-Local.ps1 -Check
```

预检核对所需文件、凭据有效期和已记录服务进程，不启动数据库，不验证在线数据库版本或求解能力。当前登录凭据有效期至 2026-12-05（具体时间以预检输出为准）。过期后需轮换本地凭据，不能通过重新初始化已有数据库解决。

若 PowerShell 阻止执行，可只对该次启动进程使用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-Local.ps1 -OpenBrowser -CopyToken
powershell -NoProfile -ExecutionPolicy Bypass -File .\Stop-Local.ps1
```

## 保留哪些文件

| 位置 | 用途 |
| --- | --- |
| `backend/.fea-data/manual-test/postgres-data/` | 专用 PostgreSQL 数据，含模型版本、任务和结果记录 |
| `backend/.fea-data/manual-test/postgres-private.json` | 私有数据库启动元数据；含管理员凭据，不要分享 |
| `backend/.fea-data/manual-test/installation/.env` | API/Worker 数据库连接与运行配置 |
| `backend/.fea-data/manual-test/installation/credential.json` | 本地登录凭据，不要分享 |
| `backend/.fea-data/manual-test/installation/data/` | 结果文件和运行数据 |
| `backend/.fea-data/manual-test/processes.json` | 最近启动的进程编号；脚本会校验进程身份 |
| `backend/.fea-data/manual-test/*时间戳*.log` | 每次启动的日志，旧日志保留 |

此前留下的 `manual-test-bootstrap.py` 可以管理原来的专用集群，但日常不需要再手动运行它；新的启动脚本直接复用已初始化的数据。以上私有运行目录由 Git 忽略，不要上传；源代码仓库不能替代数据库和结果文件备份。

## 后端更新后的注意事项

脚本只管理进程，不会替用户执行数据库迁移或更换冻结分析计划。如果后端源码、数据库 schema 或求解器版本发生变化，可能需要按后端升级说明备份并迁移；若就绪检查失败，请检查本次启动日志，不要运行 `fea init` 覆盖旧安装。

若检测到 `schema: migration_required`，启动器会立即报告数据库需要升级，并保留全部数据；不会反复等待 90 秒或自动执行迁移。2026-11-08 经用户明确授权，本机旧库已从 `0011_model_proposals` 升级至 `0012_result_exports`。升级前数据库/角色备份与内容指纹回执保留于 `backend/.fea-data/manual-test/approved-upgrade-0012-20261108T033408Z/`；现有项目、模型、版本、任务、结果、文件记录和凭据内容均保持一致。Windows PowerShell 一键启动后，前端、API、令牌认证与项目读取均返回 HTTP 200，就绪检查全部通过。以后若源码再次要求 schema 升级，仍需先备份并明确授权迁移。

前端编辑状态仍主要存于原浏览器的 localStorage。请继续使用同一浏览器、同一地址 `http://127.0.0.1:5173`；可使用 Export JSON 另存便携文件。
