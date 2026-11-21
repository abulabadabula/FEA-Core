# M21 — 冻结 mesh artifact 计划与 Worker 子阶段

此页为子阶段历史记录，当时M21整体PARTIAL；后续统一验收已完成，当前整体状态与范围见[M21总说明](M21.md)及[收口note](M21-acceptance.md)。

本页保留对应子阶段的历史源码pin与验收记录。2026-10-27后续边界分裂已实施，当前进度见[M21边界子阶段](M21-boundary.md)。

状态：本子阶段 **READY_FOR_REVIEW**；M21整体 **PARTIAL**，非ACCEPTED。文档收尾：2026-10-27。

M20保持READY_FOR_REVIEW。M21显式网格、矩形生成及冻结mesh artifact计划/原revision Worker子阶段均READY_FOR_REVIEW，整体PARTIAL。1066完整普通（JUnit146.916秒）+100真实PG17.11专项（JUnit623.111秒）单轮全过，0失败/错误/跳过；300收集、200明确deselected，2browser未收集，不代表全数据库/独立TCP/全SDK/browser重跑。另376网格/plane针对、16新真实PG与6安装包Windows Job Object隔离重放通过。177源双目标strict mypy、156schema/44路径/191TS、base31/full52复用安装、70前端+5API示例/local构建通过。plan/job/result保持源revision，编译/raw hash绑定实际分析canonical；不另存生成revision或跟随新mesh。mesh_cell_id保留FE积分点/极值/包络身份，提交/心跳/最终fence复查权限，篡改/撤权不发布结果。成功库已停止/data清除，失败证据保留。首轮Windows原生异常后续未复现，根因未确认。下一仍为M21边界member在几何/荷载/截面不连续位置兼容分裂，不跳M22。共享契约/后处理pin因接线更新，数学源码未改；Pynite engine字节保持，3D仍PyniteFEA3.2.0，自有3D/M24延期，G1/G2及既有未验边界保持。

最终成功run `.pg-test/run-6f83343fa41a41daafa410cc3e0c6c6d`：100通过/200deselected，console623.22秒，exit0/未超时/stopped/data removed；16项成功run `.pg-test/run-1b7c9edf98114645be7f30e2fcd4bfa1`（console117.37秒）。最终postgres0。源树`sha256:9624faba66be9c0edb5984c09efa2a1fc9f29f6e311741861fc7bd0b836c444c`；177个安装源逐字节相同，67包lock未改。

[永久回执](../examples/mesh-plans/acceptance.json)与[6组隔离重放](../examples/mesh-plans/README.md)记录真实SDK/ASGI/PG/安装Worker、源revision未变、错误/撤权无结果、原区域FE查询/包络与全部hash。离线重放由成功场景数据组装，保留plan/source/mesh/result身份；使用安装包真实Windows Job Object与数值进程，不另声称DB发布。

25新纯测试+16新真实PG；1066完整普通/376 mesh+plane针对/100相关PG均0失败错误跳过。Windows/Linux目标strict mypy仅静态，不等于Linux实际隔离。未重跑全数据库、独立TCP/全SDK/browser或目标云。Windows原生异常未在后续16/100整轮复现，根因仍未确认；没有禁用原生组件、改变隔离或放宽限值。共享契约/后处理pin已更新，Pynite engine未改。

实际命令：`pytest -q --junitxml=.pytest_cache/m21-binding-ordinary.xml`；`pytest tests/numerical/meshing tests/numerical/plane2d -q`；`run_postgres_tests.py --test-path tests/integration/db/test_mesh_plans.py`；最终`run_postgres_tests.py --timeout-seconds 1500`带回执所载100项selector；双目标strict mypy、Ruff/format、offline base/full smoke、`node --test scripts/check_http_client.mjs`、前端70项/local build及6组安装隔离重放均已执行。

接口/错误/hash/来源语义见[说明](../docs/frozen-mesh-plans.md)。下一仍为M21边界member在几何/荷载/截面不连续位置兼容分裂；不跳M22，M24自有3D延期，不放行G1/G2。上次文档收尾因自动审批用量限制未执行，现经正常重试恢复；源码/回执核对相同，未绕过审批。

## 实施与诊断过程记录（下列待验描述为当时进度）

在既有PlanSettings增加可选MeshSelection（artifact UUID与预期mesh hash），PlanExecution增加FrozenMeshBinding与frozen_mesh_artifact策略。冻结原字节checksum/长度、mesh/cache/source revision/实际分析模型/生成实现hash，以及轻量FE输入→原几何映射。空扩展全部省略，旧计划JSON及hash可读。

服务端读取同scope published、revision-bound、非job的input JSON，复用M12权限/完整字节校验，并要求生产者的规范typed序列化。根据真正源revision确定性重放，拒绝仅有自报hash的伪造mesh。网格拥有compiler settings；缺省解析为mesh设置，非匹配自定义设置冲突。网格冻结目前只供已启用/已验收native-plane-2d whole-model规则使用（包括已验证显式混合）。没有临时保存新的生成revision。

原revision ID/hash继续作为plan/job/result身份；编译/原始数值hash绑定实际生成canonical。Worker从被引用的blob读取固定网格，并在独立子进程重放/校验原blob checksum与内容及源绑定。提交、运行心跳和最终fenced publication再次检查mesh读取权限/状态，不跟随最新mesh或分支头。

共享plane后处理回源原区域；新增可选mesh_cell_id保留具体FE输入单元，在字段、极值控制和包络中同样传播，包络key纳入该值避免多个子单元同一自然点互相覆盖。生成节点仍以实际FE输入node ID表示，其坐标来源可从被固定的mesh artifact查询，不虚构原节点DOF。NormalizationMetadata保存同一冻结引用；parent校验该引用后才原子发布。物理求解源码未改；共享契约/后处理pin因此更新，Pynite engine未改，M24延期。

25新纯测试首轮24通过/1fixture缺失case:2（包络却引用该case），补齐显式case请求后网格与全部plane数值376项通过。177源首次strict mypy与full非editable安装通过，156schema/44路径/191TS已生成，最终Windows/Linux与base/full检查待回填。

首轮15项真实PG `.pg-test/run-b913a526e9e34b349c54b159359dfdd1` 在第3场景出现Windows native access violation，exit3221225477/未超时/stopped=true，JUnit不完整，失败库/日志保持。日志显示前2场景到达结果查询后测试失败；源码复核发现观测记录误用job.job.job_id，SDK实际是JobResponse.job_id，已修正测试。Windows Job Object ABI/句柄源码已审阅，未发现可证实原因、没有修改隔离或放宽限值；原生根因仍未确认。

纠正测试并将最终publisher回调接为完整mesh授权检查后，`.pg-test/run-e59ea716af6542b7bb2ebed3ef1c545a` 未复现native异常，6成功生成/显式混合/真实SDK/Worker/回源与5错误引用/版本/编译设置门禁均通过；第12项因测试假设不存在的/results列表接口而KeyError。该轮实际11通过/1失败/3未执行，数据保持；改为实际DB ResultSet计数验证无结果。剩余5种篡改/撤权门禁另行运行，并增加最后publication fence撤权用例。产品错误协议、鉴权与数值阈值未放宽。

下一仍为M21边界member兼容分裂/不连续位置；不跳M22，洞口/任意CAD等继续关闭。G1/G2/Linux实际隔离/云等原边界保持。无提交/推送/部署/新聊天/子代理，复用既有环境，不批量删除历史库。最终状态仅在实际成功证据后更新。

篡改/撤权专项 `.pg-test/run-31626af5ab7043fb8b88b4baba887e66` 实际4通过/1测试终态假定失败（11deselected）：queue心跳按既有契约先提交cancel_requested，因而最终cancelled/CANCELLED，而非发布回调先拒绝时的failed/ACTION_FORBIDDEN。测试按这两种确定结算组合校验，仍严格断言DB无ResultSet，不放宽权限或隔离。最终16项 `.pg-test/run-1b7c9edf98114645be7f30e2fcd4bfa1` 单轮全过（console117.37秒），未复现native，exit0/stopped/data removed。随后完整普通回归与更广计划/Worker相关PG待最终回执。
