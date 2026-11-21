# M20 — 平面/混合静力派生组合与积分点包络

状态：本子阶段与M20模块均READY_FOR_REVIEW；不表示项目ACCEPTED，不放行G1/G2。

M20平面单元与混合生产各子阶段及派生组合/积分点包络验收齐备，模块READY_FOR_REVIEW（非ACCEPTED）；955完整普通（JUnit348.182秒）+41真实PG17.11专项（JUnit830.433秒）单轮全过，0失败/错误/跳过。270收集、229明确deselected，2browser未启用而未收集；SDK本轮通过真实ASGI/数据库/安装child的包络分页，未重跑旧独立TCP/全SDK/browser/全数据库套件。169源Windows/Linux目标strict mypy、136schema/41路径/171TS、base/full复用非editable安装、70前端+5API示例/local构建和6安装CLI派生Bundle通过。当前成功新测试库正常停止/data清除，历史证据保持。下一按计划M21分析网格与结构对象映射，本轮未启动M21；M22刚接/通用MPC不在M20范围。G1/G2=false，M12/S3、M14/Linux隔离、M15大型导出、M17云/干净VM、M18发布和M36余项保留原PARTIAL。3D仍PyniteFEA3.2.0，自有3D接入M24延期。

实际最终run `.pg-test/run-9caed76313a047b1a0060f7236664956/result.json` exit0/未超时/stopped=true/data removed；六个观察包含真实revision/plan/attempt/字段与artifact校验、SDK ASGI分页与拒绝游标/跨租户访问。首个8项PG专项`run-cc7dee9c73d24e4e94376b7187e2ee19`也成功停止/清data；该轮尚无最终SDK断言，仅为前序针对证据。未出现本阶段PG失败，不与前阶段36+8补测合并。

源树`sha256:f9043857f896d7637b6d7f29621fe41e0e0e60e9b50c8af774141862b1580a6f`；solver `sha256:33ed7ab262631f1feef87455212b4d9380416bd19d5c8bec336eb8a73f7103d2`；checker `sha256:1e882216f5b488570d2d12a5d27680187fd1477345931e8634956f436d955109`；共享post `sha256:5103f33fba09db4a6ae6bbf672c3d9bbbaa934e131736aa5ee6f20b0de02d9e8`；OpenAPI `sha256:8ed19342dc25f460d328fad136b6ff23e7e6e43bb3b43610d932fdc35071b978`；Pynite engine.py `sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。见[acceptance.json](../examples/plane-derived/acceptance.json)。源码/测试hash与实际JUnit绑定；历史样例JSON不改。

M20需求核对：单元/constitutive/几何与厚度、patch/刚体/缩放/网格收敛、体力/牵引/自重、sigma_zz、混合有效DOF/机构拒绝、冻结revision/plan/attempt、独立质量与Worker/RLS发布、静力组合/包络均有实际测试。上游各子阶段回执与本轮955回归构成证据，M21网格生成、M22刚接与M24自有3D明确归后续。Windows技术范围可审阅；Linux实际隔离/目标云不在本轮验证。

依赖提示保留：Starlette TestClient/httpx弃用警告，Vite原有large-chunk提示；无新依赖/锁更新。下文保留实施与先前针对过程。

新增有界有符号/嵌套/零组合，保留原始raw/artifact与冻结revision/plan/attempt。拆分独立checker的绑定与数值评估：base先验，derived随后用原物理模式系数重新验刚度/端释放/荷载/反力/点场；聚合base/derived报告，不能用抵消掩盖坏base。二次能量重新计算；派生点张量basis明确标记。EnvelopeComponent携带点位置及控制工况，不混合Q4积分点或把分量包络拼成物理向量。

新增有鉴权/游标绑定/扫描、字节、时间和每页行数上限的envelope-queries端点及EnvelopeQuery/Slice；小summary保持。SDK新增query_envelopes并复用重试/停滞游标保护。两个DTO与新route及前端生成契约同步。

43新增数值/对抗/边界测试覆盖CST/Q4、两formulation、frame/truss/释放、独立双向应力、共边CST+Q4、嵌套/抵消、二次能量、derived篡改、非有限/预算/非法引用和非零边界。37项初测与6共边附加均通过。原4项普通/2项DB的旧“未支持组合/包络”拒绝项由本阶段正向验收替代；原混合2项DB改验未知引用最终失败且无结果。

测试实际发现并修复原稀疏诊断对全约束刚体平移的零作用量误判：加入按稀疏累加/matvec操作数估计的分量舍入误差界，输出观测数值不改，质量政策/支座/刚度不改；CST/Q4刚体位移通过，注入0.01N真实不平衡仍拒绝。首个非零边界fixture缺少已有支座，先被编译正确拒绝；补齐显式支座后暴露上述真实诊断问题。独立双向牵引fixture另补了底边UY支座，符合所用单轴解析边界；未用求解值替代expected。

运行时验收/3使用已实际通过raw解析验收的私有临时planning registry来执行真实plan/solve/normalize；外层生产注册要等post参考也通过才公开，无mock适配器/伪数值。六真实HTTP/PG/安装child派生结果与包络分页/鉴权/游标检查进行中。所有旧JSON和失败回执保持，环境复用，不批量清历史。

最终JUnit/数据库/安装/哈希/例子回执待下方补入。语义见[说明](../docs/plane-derived-results.md)。无提交/推送/部署/新聊天/子代理；Pynite engine.py保持，M24自有3D延期。
