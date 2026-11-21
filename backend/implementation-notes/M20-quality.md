# M20 — 便携结果与独立数值校验

本文保留便携质量子阶段历史；后续纯plane生产执行/共享结果/Worker发布验收见[M20-production.md](M20-production.md)，混合生产恢复仍待继续。

状态：便携结果/独立数值校验子阶段READY_FOR_REVIEW；模块仍PARTIAL。本轮实现纯CST/Q4离线结果与独立质量入口，不提前开放混合梁认证、生产plane计划、ResultBundle或Worker plane发布。

在兼容旧PlaneSolveResult的system可选字段中加入真正CSR矩阵、CompiledNode映射和NumPy/SciPy版本，复用共享SparseMatrix/NativeCaseResult/QualityPolicy/Metric/Report。新增PlaneSystemData/PlaneCheckSettings/PlaneCheckResult三种真实DTO，`fea plane-check`独立入口；请求/结果/设置都有大小限制，无pickle或假plan/attempt。

校验代码在postprocessing/plane.py，不调用solver。CST独立用有向面积/显式梯度，Q4独立形函数导数/Jacobian/2×2积分，本构使用直接矩阵；重建CSR与consistent RHS，独立polygon/edge解析合力矩。检查边界、free残差、反力、work/energy与原始积分点strain/stress/σzz、位置/体积；不能靠同时篡改K/f/r/stress自证通过。

复用共享质量策略，积分点绝对阈值/局部归一化方式和大坐标ULP处理明确记录，数值通过不等于身份/来源签名、稳定/收敛/locking或规范验算。旧无system结果仍读但检查返回PLANE_SYSTEM_REQUIRED，显式重跑旧请求才产生新数据；新格式旧严格解析器须升级。不改任何历史证据，Pynite3.2.0与M11现有共享归一化保持。

初次静态检查发现quadrature元组长度推断和value局部变量复用，已修正类型/命名；未改数值公式或放宽阈值。122项平面测试全部通过，含新增45项；802完整普通回归通过（JUnit144.177秒，控制台144.51秒），70前端+5API示例、160源Win/Linux目标strict mypy与base31/full52安装源一致/实际native+Pynite+隔离child通过。133schema/40HTTP路径/168生成TS、Ruff/format、67包offline lock、local构建通过。Linux静态检查不等于Linux运行。

本轮新增的是offline payload/checker，canonical/HTTP/生产求解/共享M11路径未改；真实PG采用明确筛选的plane_loads/plane_quality/workers，覆盖新增4项授权revision检查、原7项冻结荷载及所有原Worker/并发owner路径。此前245全套回执单独保留，不把本轮专项说成全套或把deselected说成通过；Browser本轮不重复运行，local构建和70前端测试另验。

环境继续复用.venv-m20-installed，成功新测试库data按已验保留策略清除，失败保留，旧目录不批量删除。下一仍为共享member/plane归一化/生产plan与attempt绑定/Worker发布和授权查询，完成后才M21；M24自有3D仍延期。

最终实际PG专项27通过（JUnit231.032秒，控制台231.48秒），0失败/错误/跳过，220明确deselected；另2个browser用例按未启用开关未收集。覆盖新增4个授权冻结revision便携校验/篡改拒绝、原7荷载、15Worker发布/fault与1并发owner测试。`.pg-test/run-a29bca62d02f409dbf7d6e8972ff1d0e/result.json`exit0/未超时/stopped=true、data_removed、postgres0。此前完整245全套是上一子阶段证据，不与本轮专项合并宣传。

安装包实际CLI生成6组CST/Q4 tension/plane-strain/body便携结果与通过报告；独立120/200N、6e-9/5.46e-9m、σzz=0/360Pa检查通过。独立checker拒绝K/f/r/stress一起翻倍的自洽伪造（exit2），失败指标含stiffness/RHS/reaction/point stress。`examples/plane-quality/acceptance.json`绑定802/27 JUnit、4真实DB观察、安装/Node/Hash/清理与6+1样例；旧所有阶段JSON不改。

源树`sha256:f6b0fde187a8594eded0c2fd582decc12485dc3cb01dfb95d0ba812ec1a4b6d5`；solver实现`sha256:375d5596ebc626611b0b85fca6e8bba44adb63eb53b5ff36986e39ab9b78a16c`；checker实现`sha256:d1e58ba096f991362dcfa667ddcb599a3a4e467f9fb271b210caf01a27cfd67b`。OpenAPI与M11/Pynite实现hash保持上阶段值，G1/G2=false。无提交推送、部署、新聊天或子代理。
