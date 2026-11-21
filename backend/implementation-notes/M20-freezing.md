# M20 — 正式边界面力与版本冻结子阶段

本文保留荷载冻结子阶段历史；后续纯plane生产执行/共享结果/Worker发布验收见[M20-production.md](M20-production.md)，不改本页历史回执。

状态：正式荷载冻结子阶段READY_FOR_REVIEW；M20仍PARTIAL。本轮接入canonical模型/版本/编译/实际离线求解，不提前开放生产plane计划、便携raw、共享后处理或Worker结果发布。

新增`EdgeTractionLoad`：独立`edge_traction` kind、明确target_id/edge/global/value，value为Pa的三分量向量，2D的Z必须0，edge为原逆时针connectivity的零起点边索引。与N/m³体力和3D surface_traction严格区分。荷载模式、目标、边号和力值参与canonical revision与compiled hash。

复用既有ModelService/不可变revision、M07校验/编译及native稀疏内核；CompiledLoad仅edge_traction携带edge，旧荷载不增加edge:null。M20第一阶段六组历史请求的revision/compiled/request hash与实际数值保持。旧离线edge_tractions集合继续可用；与canonical荷载重复ID拒绝，显式不同ID贡献可相加。

移动受元素分布荷载作用的几何会改变加载边长/体积，已将这类移动纳入M19受保护loads域；仍须当前project:manage，预览不授权应用。没有新增任意patch、弱支座或工程参数猜测。

新测试包含CST/Q4与两种plane假设的真实冻结面力求解、每个荷载字段hash绑定、错误引用/边号/Z分量/坐标/非有限数值、旧六组算例hash与数值兼容、双CLI、混合旧/新荷载和受保护几何，以及真实PG/HTTP旧新revision不串改、授权编译与拒绝未验证生产计划。

新增测试数据库保留策略：只在当前新建run成功、0跳过、实际停库、PG marker/绝对路径/目录联接检查通过后移除其data，回执/JUnit/日志保留；失败/不完整/活跃或未知路径保留，`--keep-database`显式保留。历史105轮目录及业务数据不批量删除，当前M20安装环境更新复用。目录联接越界等边界用真实文件系统测试，再由真实PG成功轮验证实际清理。

已执行首批45项测试：首次44通过/1失败是新的compile-model fixture缺少显式schema_version，按正式CanonicalModel序列化修正；45项重跑全部通过。首轮真实PG7项3通过/4失败，原因为fixture在同分支重复创建草稿被既有唯一约束拒绝；改为真实draft ID+ETag更新，未修改生产约束/数值容差。失败轮`run-8a2e738e6fba4f23bd00447a6f4cd5ef`已停库且按新策略保留data/日志；第二轮7项全部通过，`run-47b7797b45b041879daf55a5ee8a3a09`成功停库后data实际移除、回执和日志保留。

第一阶段`examples/plane/acceptance.json`及所有历史模块回执保持，不用新代码重写旧结果。本轮永久证据位于`examples/plane-freezing/`。

完整普通回归首次753通过/4契约快照失败，原因是新增类型后尚未重新导出schema；原报告另存`m20-freezing-ordinary-before-schema-export.xml`。同步130个schema/40HTTP路径/165生成TS后，757普通完整重跑通过（控制台122.10秒，0跳过）。70前端、5API示例、local构建及base/full非editable安装通过，159安装源字节一致；沿用`.venv-m20-installed`，未新增阶段环境目录。完整245真实PG/Browser/Worker回归期间源码/测试/运行harness保持冻结。

最终完整245真实PostgreSQL17.11测试通过（JUnit 1643.096秒，控制台1643.38秒），0失败/错误/跳过，含新增7项、SDK5、两个真实Edge工作区及全部原Worker/恢复/授权回归。实际回执`.pg-test/run-6fd718db093d4625bb38af706c2892fa/result.json`为exit0/未超时/stopped=true，`database_data_cleanup=removed_after_success`、`database_data_retained=false`，postgres进程0。757普通JUnit 122.041秒；159源Windows/Linux目标strict mypy、Ruff/format、67包offline lock通过。Linux类型检查不等于Linux运行；历史Windows原生异常仍不宣称已修复。

本轮修复测试数据库成功轮次的累积，未批量删除旧集群或失败诊断；失败轮8a2e保留，专项成功47b7与最终成功6fd7的data实际移除。M20下一仍为便携plane raw、共享应力/应变字段与独立质量/provenance、正式plan/Worker发布/授权结果查询，完成后再M21。3D固定Pynite3.2.0、自有3D M24延期；无提交推送、部署、新聊天或子代理。

四组CST/Q4、plane-stress/strain的正式canonical/离线请求及结果由已安装wheel的两条CLI实际生成，独立面力合力120N、UX=6e-9/5.46e-9m、σzz=0/360Pa通过。`examples/plane-freezing/acceptance.json`绑定757/245完整JUnit、31/14/7新测试、四组真实数据库旧新revision观察、安装/Node/清理与所有历史回执hash。源树`sha256:f41ce1ee7aff9c14f5553d686dfa1048b7e1929dc49312123c797c16983f1c5c`；plane实现`sha256:df73c673341181aa64c41c1ad0e4a63163111775919447d193fb6c39645ac57b`。Pynite与M11实现hash保持第一阶段值，G1/G2仍false。
