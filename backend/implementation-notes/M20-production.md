# M20 — 纯 plane 生产执行与统一结果

最新派生组合/积分点包络与M20验收核对见[M20-derived.md](M20-derived.md)；本页保留原子阶段历史，不将旧PARTIAL或拒绝范围当作当前能力。

后续混合生产共享结果/Worker子阶段见[M20-mixed-production.md](M20-mixed-production.md)；本页保留当时范围与验收历史，当前状态以最新note为准。

状态：纯plane生产执行子阶段READY_FOR_REVIEW；M20模块仍PARTIAL。

后续offline混合member恢复/独立质量子阶段已验，见[M20-mixed.md](M20-mixed.md)；本页保留纯plane生产历史，混合生产发布仍待继续。

新增需显式allowlist的`native-plane-2d`，独立纯CST/Q4整规则、真实解析验收receipt和版本化生产raw封套，接入原Planner/持久plan/job/隔离child/原子发布/结果查询。3D仍PyniteFEA3.2.0；不修改其engine.py。纯plane生产先行，混合梁/面共享生产恢复、额外后处理组合/包络明确拒绝，模型内linear_add继续支持。

最终验收：838完整普通（JUnit190.747秒，控制台191.26秒）+65真实PG17.11专项（JUnit457.505秒，控制台457.52秒）+70前端+5API示例全部通过，0失败/错误/跳过。254项收集、65 selected、189 deselected；另2个browser按未启用开关未收集，本轮未重复SDK/browser/全数据库验收，不与旧245全套混称。覆盖32新数值接口、4实际隔离child、7新PG/HTTP，既有Native/Pynite计划/HTTP/Worker、权限/取消/lease/原子故障回归通过。

`.pg-test/run-c0bf71ee434c46fdb24fe13101f2ec46/result.json`exit0/未超时/stopped=true、成功data实际清除，postgres进程0；两轮失败data/日志/JUnit保留。163源Windows/Linux目标strict mypy、Ruff/format406文件、67包offline lock、134schema/40路径/169TS通过。base31/full52非editable安装复用并检查163源字节一致、wheel迁移HEAD0011、实际Native/Pynite/隔离child/私有artifact；local前端构建通过。Linux静态检查不等于Linux运行。

安装包CLI实际生成CST/Q4×两formulation四组model/request/共享Bundle，1200Pa拉伸、σzz=0/360Pa与点坐标/无量纲应变检查通过。四个真实DB观察另含实际plan/attempt/原子发布/分页/投影/作用域/不变revision。`examples/plane-production/acceptance.json`绑定全部JUnit/安装/Node/清理/4+4样例/解析验收与测试源码hash；CLI Bundle明确未在数据库发布，生产发布来自DB观察。

源树`sha256:eae4e8c51bde6c483c568c98cb22be3dd415d9a71ce2bcfb0bd7ddc74206a4b8`；solver `sha256:afba1851ec147796306020b7379a590aa44d20ee1c43595fa457ce8393f45779`；checker `sha256:fc3fcd1424722db53ddcb7d50962fd389f26c6e4ed8abad6f4c64880537f8599`；共享后处理`sha256:65f5b9b4dba254f7cce9864ac40b1c0514da32d2fca1c0b210507bd9429b10ff`；OpenAPI `sha256:d54f2f7fb2470ce9d9fbee98612c15aae89aa02f6dc1ae4219f06e8b097ef583`。Pynite engine.py仍`sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。M11/capability pin有意更新，旧execution不静默升级；旧revision/result/全部历史JSON证据保持。

下一继续混合member/plane生产恢复及明确plane后处理组合/包络范围，然后才M21。G1/G2=false，M24自有3D延期；无提交推送/部署/新聊天/子代理。历史Windows原生异常观察仍不宣称已修复。下文保留本子阶段实施/失败修正过程。

共享ResultField增加Pa应力与无量纲应变积分点行，保留原始点编号/自然与物理坐标/积分体积/源映射、σzz与工程γxy。不存在的UZ/转动保持不可用，summary控制位置保留积分点，不沿用梁符号或轴向应力标签。ResultQuery分量投影和游标分页复用既有授权/文件路径，投影仍携带完整点位置。

共享normalizer调用独立plane checker，绑定实际revision/plan/attempt/compiled/engine/recovery与policy/hash；失败报告进入原Worker质量门禁。portable数学payload仍诚实标offline，生产身份由外层封套负责，不把旧离线结果改为生产发布证据。

初始化首轮发现新解析fixture的node c和case c违反全局ID唯一，已改为case:1；初轮新adapter把canonical envelope误当model，已按既有`json["model"]`语义修正；mypy指出节点/积分点component tuple复用，改为明确变量，并将DOF索引预构建为线性扫描。没有改变公式、放宽阈值或重写旧证据。

新增32项数值/接口/失败关闭测试已通过；完整普通回归、实际PG/HTTP/Worker验收、安装与静态检查结果随后记录。操作说明见[plane-production](../docs/plane-production.md)。

首轮真实PG专项65项中61通过/4新plane失败（0skip，189deselected），回执`.pg-test/run-1bde1706328d481fba17a47ee43670ab/result.json`已stopped且失败data保留。子进程实际完成，但plane normalizer把`policy_hash`误算为QualityPolicy子集；既有父进程要求完整PostprocessSettings，因此正确以RESULT_INTEGRITY_INVALID拒绝发布。修正为既有full-settings语义，不放宽父进程门禁；新增4实际隔离CST/Q4两formulation测试，成功验证完整元数据且阈值子集hash篡改仍拒绝。4项针对测试已过，完整普通/数据库专项正在重新执行；初轮834普通日志/JUnit另存，不将初轮数据库说成成功。

修正后838完整普通通过（JUnit190.747秒，控制台191.26秒），双目标类型/安装检查重过。第二轮真实PG的4新测试已通过求解/原子发布/summary/分页/投影/strain和跨项目查询，随后错误断言同tenant owner的第二个凭据必须读summary 404，实际200是正确授权：scopes[0]/[1]同principal，仅scopes[2]为跨租户账号。只修正该测试使用headers[2]，不修改/放宽授权实现。第二轮`run-ef395f7aa2004361ad7500bb872d13e1`仍61通过/4失败、正常停止/失败data保留；最终同65项重新执行。源代码/838普通/安装/前端证据保持有效，新增DB测试不属于普通收集范围。
