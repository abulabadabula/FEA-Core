# Repository 与事务契约

`application/ports/repositories.py` 定义唯一 ports；原 `application.ports.RevisionRepository` 保留 re-export，get(scope, revision_id) 调用兼容。返回 `domain/persistence.py` / M02 DTO，不返回 ORM。

`PostgresUnitOfWork(engine, trusted_project_scope)` 每次只处理一个 tenant/project/principal，Session 不跨请求或线程共享。每个并发任务使用自己的 UoW。

```python
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork

# URL 由后端秘密配置注入；scope 由可信身份/授权层构造。
engine = make_engine(database_url)
with PostgresUnitOfWork(engine, scope) as uow:
    project = uow.projects.create("My project")
    model = uow.models.create("Frame", 2)
    branch = uow.branches.create(model.model_id, "main")
    uow.commit()
engine.dispose()
```

没有 commit 则回滚；异常也回滚并关闭 Session。commit/rollback 后不能继续使用该事务，返回 TRANSACTION_CLOSED。Repository 的 flush 不提交，允许 M06 将“保存 revision + head CAS + validation report”放在同一事务；CAS 失败会连新 revision 一并回滚，不留下正式孤儿版本。

| Repository | 当前实际行为 |
| --- | --- |
| Project | 当前 scope 对应项目 create/get/rename/delete；项目含模型时外键阻止删除 |
| Model | create/get；dimension 明确且符合 2D/3D |
| Branch | create/get；compare_and_set_head 同时比较 expected version 与 head UUID |
| Draft | create/get/replace；替换按 expected version 比较，JSON 深拷贝 |
| Revision | add/get；保存不可变 bytes/JSONB/hash/library；get 拒绝与事务不同 scope |
| Plan/Job | M13已有实际scoped repositories，与原UoW共享session；plan读取/hash校验、幂等提交、预算/事件和取消均不自行commit |
| Result | M14/M15接入原子发布/查询；当前无假result表或succeeded入口 |

`RevisionRepository.add` 是持久层原语，接收服务已确定的 source profile 与 canonical model；执行结构/引用检查与冻结。M06 必须调用 M03 的服务端导入结果，不能让客户端自报 canonical/hash 或身份。M04 不把导入后的模型称为可求解模型。

连接池默认 rollback-on-return；作用域和超时全部用事务级设置，不发出 SET SESSION 身份。真实单连接复用测试检查 commit/rollback 后三个上下文均为空、无上下文读不到数据。不要在业务代码中手动设置 session 级租户变量。

默认单事务 statement timeout 15 秒、lock timeout 5 秒、idle-in-transaction timeout 30 秒；重计算不在事务里运行。后续迁移/Worker 按明确用途扩展预算，不在长时间等待 LLM/求解时占住事务。没有自动重试：调用方需重读状态，再以幂等/CAS 语义决定重试。

稳定错误包括 RESOURCE_NOT_FOUND、SCOPE_MISMATCH、PRECONDITION_FAILED、RESOURCE_CONFLICT、DB_REFERENCE_INVALID、DB_CONSTRAINT_VIOLATION、DB_ACCESS_DENIED、IMMUTABLE_REVISION、DB_TIMEOUT、DB_RETRY_REQUIRED、DB_UNAVAILABLE、UNSAFE_DATABASE_ROLE。数据库 DETAIL、SQL 参数、URL/密码不进入公共错误。资源不存在与跨作用域不可读使用相同简洁错误。

没有新增项目/版本 HTTP route，API schema 不假装包含尚未实现的业务操作。M04 只增加 4 个 DTO JSON Schema（Project/StoredModel/Branch/Draft）；已有 canonical/hash 契约不变。health readiness 如实区分数据库未配置/未探测，仍为 503，不把驱动已安装当连接健康。
