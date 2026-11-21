# M20 — 混合生产规范化与 Worker 发布

最新派生组合/积分点包络与M20验收核对见[M20-derived.md](M20-derived.md)；本页保留原子阶段历史，不将旧PARTIAL或拒绝范围当作当前能力。

状态：本子阶段READY_FOR_REVIEW；M20整体PARTIAL。

M20纯CST/Q4与混合frame/truss+plane生产子阶段均READY_FOR_REVIEW；混合整规则解析门禁、共享member/积分点结果、真实RZ mask和Windows隔离Worker发布/查询已验。916完整普通（JUnit231.016秒）+37项真实PG不同用例覆盖：首轮36通过/1测试精确站点查找失败，修正测试后全部8项mixed生产专项重跑通过（JUnit103.443秒）；不是37项单轮全绿，0 error/skip。70前端+5API示例、local构建、167源Windows/Linux目标strict mypy、base/full复用非editable安装、134schema/40路径/169TS和6安装CLI共享Bundle通过。额外plane/mixed后处理组合/包络仍关闭，M20整体PARTIAL，下一仍补齐M20余项，之后才M21。G1/G2=false；Linux实际隔离、目标云和大型导出保持原未验范围。3D仍PyniteFEA3.2.0，自有3D/M24延期。

成功follow-up `.pg-test/run-59c6a552137c4dc2a8cb791b83ddb8d7/result.json` exit0/未超时/stopped=true/data removed。首轮`run-48b2ec82cb404e1e8a16e1742e4162f0` 37项、36通过/1 StopIteration失败（JUnit基线保留），实际发布artifact站点0.4999999999999997与位移正确；修正位置查找为既有1e-12 m去重精度，源码/质量阈值均未修改。有效37用例由首轮36成功与后续8成功的并集验证，不把两轮合计44执行数当作44不同用例。成功新库data清除、失败data保留；postgres进程0在最终收尾核对。

源树`sha256:e326860d8def5fbe52f31c28a33ecbe7438947a08c2feb4f4d6ed66e5afb313a`；solver `sha256:99719e5c30bdaf29a7ac0fbaec9674e98958a108bd82152fe33d07183a288005`；checker `sha256:bea420272962345b9a0fea60f7e0f838bd0e3bf61d7bdb191a558bb2f7bb8fd1`；共享post `sha256:63d4d891144ac2e162880f95c9bcc28a1bb8567fb6719d40bf899f77a4699e02`；OpenAPI `sha256:a092fc4a8d3ada3f76c795a5fd3d0d9ded7e106e77ebe77155f881ec8904c444`；Pynite engine.py `sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。源与测试hash/完整JUnit/6发布观察/6安装CLI结果见[acceptance.json](../examples/plane-mixed-production/acceptance.json)。所有旧JSON保留。

两个依赖提示保留：Starlette TestClient的httpx弃用提示，Vite既有large-chunk构建提示。未升级依赖或扩展范围来消除提示。下文保留实施/初轮验证过程。

实现显式native-plane-2d混合整模型规则及requires_any_elements条件，保留纯plane规则；解析验证门禁升级/2，实际覆盖CST/Q4、两formulation、frame/truss并联轴力与单/双端释放。失败时注册关闭，不在HTTP内求解。member_stations严格冻结并绑定portable request hash，采样与field预算沿用有界策略。

共享member_rows提取既有M11恢复/符号/多项式控制点代码，Native原路径和混合路径共用。独立checker仍在输出前重建plane与member，不拿serializer作为质量证据。共享输出保留面积分点与沿杆站点、真实RZ/moment mask、释放内部转角、两种控制位置与明确summary basis/stress scope；完整PostprocessSettings hash和已有fencing/原子发布保持。

26新增普通针对测试和6新增真实隔离child，8新增真实PG包含6发布/分页投影/授权/不变revision场景与2未实现后处理请求拒绝；既有4混合冻结测试改为验证当前plane计划可选，同时逐一选native-2d/Pynite应拒绝。原纯plane测试中旧member拒绝项由新混合正向验收替换，纯plane rotation仍拒绝。

初轮针对检查发现错误地把member_stations传入ResultSummary、测试试图构造schema本已拒绝的UX释放；分别修正元数据参数和测试范围。机构测试确认实际稳定错误NUMERICAL_INSTABILITY，不改内核/容差，也不使用虚构支持。随后85针对回归通过。最终完整回归/PG/安装与契约结果待正式回执。

技术语义见[混合生产说明](../docs/plane-mixed-production.md)。额外plane/mixed后处理组合/包络仍关闭；M22刚接不在此阶段，M24自有3D继续延期，Pynite engine.py不改。Linux静态检查不冒充实际隔离。所有旧JSON证据保持，不批量清旧测试库、不新建阶段venv、不提交推送/部署/新聊天/子代理。

真实PG首轮发现双端释放的HTTP测试按station==0.5精确查找，而多项式控制站点与样本站点按既有1e-12/L规则去重后实际保存0.4999999999999997；实际发布fields已存在且跨中位移-6.510416666666666e-6正确。修正测试查找使用1e-12 m位置容差，数值值比较不放宽；示例生成器也强制至少找到并验证一次释放跨中，防止精确查找导致空验证。源码/数值内核/质量门槛未改；首轮失败回执会保留，后续最终PG重新执行。
