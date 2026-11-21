# M22 Body二维生产接线

显式 `native-body-2d` 引擎和 `compiler.constraint_policy="body_rigid_2d"` 将已验证的[Body数学路径](body-rigid.md)接入冻结revision/plan、隔离Worker、独立共享质量检查和原子结果发布。服务与Worker均须显式配置allowlist；默认仍为空。原 `body_rigid_offline` 不能创建生产Body计划，普通native/Equal/diaphragm/plane/Pynite不增加Body能力。

范围为2D Euler–Bernoulli frame/truss静力基本工况中的不重叠Body组。每个Body节点需原活动UX/UY/RZ，采用 `u_s=u_r+theta_r×delta`、`theta_s=theta_r`，显式参考点、非零给定位移、局部RZ释放和重合框架节点刚接均保留。组外纯桁架DOF独立；不虚构转角、支座或弱弹簧。三维Body生产编译/求解、Pynite Body、plane/shell/solid连接、重叠/混用组、源/派生组合和包络仍关闭。三维离线运动学编译不是生产求解，自有3D/M24继续延期，PyniteFEA3.2.0内核未改。

## 启用与请求

服务/Worker的 `FEA_SOLVER_ALLOWLIST` 加入 `native-body-2d`。初始化支持 `fea init --solver native-body-2d`，直接数值CLI支持 `fea solve-model --engine native-body-2d --normalize`；专用 `body-capabilities` 仍描述离线接口，生产能力由已有鉴权capabilities API返回。

```json
{
  "analysis": {
    "kind": "linear_static", "case_ids": ["c"],
    "output_fields": ["nodal_translation", "nodal_rotation", "support_force", "support_moment", "constraint_force", "constraint_moment", "member_force", "member_displacement"],
    "wall_time_seconds": 60, "memory_mib": 256
  },
  "solver": {"allowed_engines": ["native-body-2d"]},
  "settings": {"compiler": {"constraint_policy": "body_rigid_2d"}, "postprocessing": {}}
}
```

沿用保存revision→创建plan→按plan ID/hash及幂等键提交job→查询job/result/字段，不增加求解HTTP路由或数据库迁移。HTTP计划不执行数值循环。新引擎必须实际通过12类独立解析与真实adapter归一化校准才广告规则：偏心、无偏心、给定转角、沉降双工况、全给定、释放、局部/全局均布、自重、重合节点刚接、独立组和组外原桁架。任何校准失败均不能广告能力。

## 冻结与发布

Compiler保存原DOF、原支座、稀疏T/u0和mpc plugin hash，生产映射标记 `native_transform_once` 且dimension必须为2。数值层只施加一次约束，采用TᵀKT及Tᵀ(f-Ku0)，共享一次LU跨工况恢复原构件。全给定q=0无LU。变换K负责实际稳定性检查，编译/计划成功不表示稳定，机构在子进程明确失败且不发布结果。

`BodyExecutionRaw`（fea-body-execution/1.0）将未认证BodySolveResult绑定到源revision、plan ID/hash、engine/adapter/recovery和外层attempt。数学raw仍保留stage=offline_body_raw及quality_certified/publication_ready=false；不伪造其他引擎raw。共享后处理核对冻结绑定、原DOF/映射、请求/options和实现pin，再执行独立源坐标C、原K/f积分、仿射兼容、原系统平衡、约束作用/虚功/自平衡和成员恢复检查，通过后才生成标准ResultBundle。

现有Worker执行Windows Job Object、BLAS/CPU/内存/输出预算、心跳/取消和进程树、lease/fencing、提交/执行/最终发布验权及事务原子发布。数值子进程不接收数据库凭据。机构、质量失败、篡改、撤权或失去lease不能留下正式结果；暂存文件保持私有。

## 结果语义

- nodal_translation/nodal_rotation：原活动DOF，m/rad，global node。
- support_force/support_moment：原物理支座，N/N·m；Body从节点不会自动成为支座。
- constraint_force/constraint_moment：作用于结构的Cᵀλ，全局节点N/N·m，仅实际参加方程的原分量可用。
- Body从节点RZ参加转角相等方程，其约束力矩可用；这与diaphragm的独立从节点RZ不同。原局部释放端内部转角可与Body节点转角不同，释放端内力按原构件恢复。
- 原成员局部结果/站位、释放、分量mask、受验证的轴向应力范围沿用M11。独立λ及其原DOF/几何系数留在私有raw。

现有鉴权查询支持节点/工况过滤、FX/FY/FZ和MX/MY/MZ分量投影、游标分页。不可用返回null/availability=false，数值零仍可用。源revision字节和原支座/约束不被修改；归一化metadata绑定真实plan/attempt及质量policy，design_code_checked仍为false。

两根偏心柱的手算θ=1/280 rad、参考约束M=-75 N·m、从节点约束M=-125/7 N·m；给定参考θ=.01时原物理支座M=180 N·m，与参考约束M=-210 N·m分开。释放端内部θ=1/60而Body节点θ=1/180，不能相互覆盖。

## 预算与兼容

50000原DOF、32个已声明基本工况、100000成员采样和1000000保守质量工作量；prepare检查已知数组内存下界，Worker执行实际硬限制。数学raw上限64MiB，字段行预算超限禁止发布，未作大型模型性能保证。

无Body payload继续省略body_data，旧已发布结果保持可读。共享实现pin更新后，重新执行应创建当前实现的新plan；历史Equal/楼板/Body离线回执保持原pin，不改写旧证据。

实际验收状态见[实施note](../implementation-notes/M22-body-production.md)，数据和可重复运行命令见[示例](../examples/body-production/README.md)。Linux仅静态检查，不计作实际Linux隔离；云/S3、全数据库和browser重跑等既有未验边界不变。
