# M22 Equal生产接线

本子阶段将已验证的Equal数值路径接入冻结plan、Windows隔离Worker、共享M11质量检查和原子结果发布。数学与符号仍见 [Equal说明](equal-mpc.md)。范围为2D Euler–Bernoulli frame/truss及其共用节点混合、静力基本工况、非零给定位移和RZ端释放。XY diaphragm、Body、plane/shell/3D MPC、源组合、派生组合及包络保持关闭；不靠关闭检查或忽略对象支持这些组合。

## 显式启用

服务与Worker都需配置 `FEA_SOLVER_ALLOWLIST` 包含 `native-equal-2d`，默认空列表不变。普通 `native-2d`、`native-plane-2d` 和Pynite不能计算Equal，新的独立引擎不能自动改成这些引擎。初始化CLI支持 `--solver native-equal-2d`；直接数值CLI支持 `--engine native-equal-2d`。

请求必须采用 `compiler.constraint_policy="equal_2d"`。原 `equal_2d_offline` 仍只能通过离线入口或读取编译信息，不能创建生产Equal计划。`fea equal-capabilities` 返回专用离线接口的范围；生产能力由现有鉴权capabilities API返回。

```json
{
  "analysis": {
    "kind": "linear_static",
    "case_ids": ["c"],
    "output_fields": [
      "nodal_translation", "nodal_rotation", "support_force", "support_moment",
      "constraint_force", "constraint_moment", "member_force", "member_displacement"
    ],
    "wall_time_seconds": 60,
    "memory_mib": 256
  },
  "solver": {"allowed_engines": ["native-equal-2d"]},
  "settings": {
    "compiler": {"constraint_policy": "equal_2d"},
    "postprocessing": {}
  }
}
```

API流程沿用保存revision→预览/创建plan→按plan ID/hash与Idempotency-Key提交job→查询job/result/字段。HTTP不求解。生产注册必须先实际通过9类轴向/EB解析与独立检查，再通过真实adapter归一化；失败不广告能力。校准含荷载分配、非零u0双工况、全给定位移、转角/端释放、混合杆梁、局部/全局均布与自重，结果比较使用手工公式。

## 冻结、求解和发布

编译器产生原DOF、原物理支座、确定性方程森林和 `application="native_transform_once"` 映射及plugin hash；数值层仅一次组装/仿射变换，复用缩放稀疏LU与原成员恢复。实际变换K负责机构/病态检查，因此compilation-ready或plan生成不代表稳定性已验。机构在子进程明确失败且没有发布结果。

新 `EqualExecutionRaw` 使用 `fea-equal-execution/1.0`，绑定源revision、plan ID/hash、engine/adapter/recovery及外层attempt。嵌入原有便携数值payload；其 `offline_equal_raw` stage、`quality_certified=false`、`publication_ready=false` 仍表示未认证的数学数据，不用旧NativeRawData伪装生产结果。共享后处理核对冻结模型、请求/options、实现pin和metadata，独立重算K/f与约束/物理平衡，之后才产生 `ResultBundle`。

现有Worker负责限制BLAS/CPU/内存/输出、心跳/取消与进程树、提交/执行/最终发布的验权、lease/fencing和原子发布。没有第二个队列/发布器，也不向数值进程传递数据库凭据。真实撤权测试在发布最终fence前修改成员权限，允许已有失败/取消两种事务顺序，均禁止结果和published artifact。

## 可查询结果

| 字段 | 单位/位置 | 可用性 |
| --- | --- | --- |
| nodal_translation / nodal_rotation | m / rad，global node | 原活动DOF |
| support_force / support_moment | N / N·m，global support | 仅原物理支座，不把受约束节点当支座 |
| constraint_force / constraint_moment | N / N·m，global node | 仅参加Equal方程的分量；符号为对结构的 `C.T*lambda` |
| member_* | 沿原成员局部坐标/站位 | 沿用M11的释放恢复、分量mask及截面轴向应力范围 |

约束字段的component names分别为FX/FY/FZ与MX/MY/MZ，可用现有鉴权字段查询做节点/工况过滤、分量投影和cursor分页。未参加方程或失活的分量返回null/availability=false，数值零仍为available=true。独立方程的lambda与其DOF、primary/secondary原索引留在私有raw artifact；移动/转动方程的乘子单位分别为N/N·m。非共点全局Equal可能提供力偶，不代表刚臂。

源revision字节/支座/约束不被求解修改。归一化metadata与raw checksum绑定实际冻结plan/attempt、原DOF/约束映射和质量policy；设计校核标志保持false。旧无Equal raw序列化不新增空equal_data字段，旧schema与已有result仍可读取；重新执行需要当前实现pin的计划。

## 限制与验证

Equal仍限制50000原活动DOF、32个已声明基本工况、100000成员采样和1000000保守质量工作量；新引擎在计划验证阶段检查已知预算，准备阶段检查已知数组内存下界，实际隔离进程执行硬限制。质量和字段行预算超限禁止发布。未作大型模型性能保证。

本轮测试与实际证据见 [生产note](../implementation-notes/M22-production.md)及[示例](../examples/equal-production/README.md)。六组数据库捕获随后通过安装包Windows隔离runner重放，并使用安装包CLI生成共享Bundle；重放是数值验证，不重提旧数据库任务。实际Linux隔离、目标云/S3、完整数据库/浏览器重跑不计入本子阶段。

```powershell
.\.venv-m20-installed\Scripts\fea.exe solve-model examples/equal-production/axial.model.json --request examples/equal-production/axial.plan-input.json --engine native-equal-2d --revision-id 00000000-0000-0000-0000-0000000000dc --normalize
.\.venv-m20-installed\Scripts\python.exe scripts/replay_equal_production.py --capture-directory examples/equal-production
```

第二条命令的capture目录应包含最新真实测试产生的 `equal-{kind}.context.json`、raw/fields/header和观察回执；旧pin会被拒绝。该脚本验证非editable安装并保留真实数值源数据。3D仍用PyniteFEA3.2.0，自有3D/M24按用户要求延期。

示例目录自身也可作为capture目录。重放会更新isolated/CLI输出、运行测量及replay.json；acceptance.json保留验收时的文件快照，重放后应按新报告重新核对文件hash。
