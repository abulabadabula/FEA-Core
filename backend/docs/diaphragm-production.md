# M22 XY diaphragm生产接线

显式引擎 `native-diaphragm-2d` 配合 `compiler.constraint_policy="diaphragm_xy_2d"`，将[离线数学路径](diaphragm-xy.md)接入不可变revision/plan、隔离Worker、独立共享质量检查及原子发布。默认服务/Worker allowlist仍为空，需两端均显式配置；不改变普通native、Equal、plane或Pynite的能力。离线策略仍不能创建生产楼板计划。

范围为XY平面、具有原活动UX/UY/RZ的参考节点、同Z的非重叠楼板组、2D Euler–Bernoulli frame/truss静力基本工况。允许非零支座给定位移、RZ端释放、杆梁混合、局部/全局均布和自重。参考节点必须在组内，从节点转角独立；无虚构DOF、弱弹簧、penalty或自动支座。Body、重叠/混用组、源/派生组合与包络、plane/shell/3D MPC仍关闭。自有3D/M24延期，PyniteFEA3.2.0内核未改。

## 请求与运行

现有API流程：保存revision → 创建plan → 按plan ID/hash及幂等键提交job → 查询job/result/字段。HTTP计划不执行数值循环。初始化CLI支持 `--solver native-diaphragm-2d`，数值CLI支持 `--engine native-diaphragm-2d`。离线 `diaphragm-capabilities` 描述离线入口；生产能力由现有鉴权capabilities API返回。

```json
{
  "analysis": {
    "kind": "linear_static", "case_ids": ["c"],
    "output_fields": ["nodal_translation", "nodal_rotation", "support_force", "support_moment", "constraint_force", "constraint_moment", "member_force", "member_displacement"],
    "wall_time_seconds": 60, "memory_mib": 256
  },
  "solver": {"allowed_engines": ["native-diaphragm-2d"]},
  "settings": {"compiler": {"constraint_policy": "diaphragm_xy_2d"}, "postprocessing": {}}
}
```

编译器冻结原DOF、物理支座、稀疏T/u0及mpc plugin hash，标记 `application="native_transform_once"`；数值层一次施加仿射变换，共享一个稀疏LU跨工况恢复原构件和支座/约束作用。全给定位移允许零维约化系统且不做LU；计划生成不代表稳定性，实际变换K奇异时子进程失败而不发布。

`DiaphragmExecutionRaw` (`fea-diaphragm-execution/1.0`) 绑定revision、plan ID/hash、引擎/adapter/recovery及外层attempt，内嵌未认证数学数据；原stage和quality_certified/publication_ready=false保留。后处理核对冻结绑定、源模型/options及实现pin，再独立从源坐标构造C、积分原K/f并检查仿射兼容、原系统平衡、虚功、约束自平衡和释放构件恢复，合格后才生成标准ResultBundle。修改数学raw或矩阵不能绕过质量门。

旧已发布结果仍可读取；共享后处理实现pin更新后，重新执行须创建绑定当前实现的新计划，历史回执保留原pin。

Worker复用既有Windows Job Object、BLAS/CPU/内存/输出限制、心跳/取消、lease/fencing、执行及最终发布验权。数值子进程不接收数据库凭据，无新增队列、发布器、HTTP路由或数据库迁移。

## 字段语义

- nodal_translation/nodal_rotation：原活动DOF，m/rad。
- support_force/support_moment：仅原物理支座，N/N·m。
- constraint_force/constraint_moment：作用于结构的Cᵀλ，全局节点N/N·m；只显示实际参加方程的分量。
- 偏心楼板参考RZ参加力臂方程，可查询约束力矩；从节点RZ独立，约束力矩返回null/availability=false，已有转角仍可查询。数值零与不可用明确区分。
- member_force/member_displacement：沿原构件局部轴及站位，保留释放端内部转角恢复。

现有鉴权查询支持节点/工况过滤、FX/FY/FZ或MX/MY/MZ分量投影、游标分页；λ与独立方程、DOF和几何力臂留在私有raw。源revision字节不变，metadata绑定实际plan/attempt和质量policy，design_code_checked仍为false。

## 预算与证据

限制50000原活动DOF、32个已声明基本工况、100000成员采样、1000000保守质量工作量；prepare检查已知数组内存下界，隔离进程执行硬限制。raw上限64MiB，字段行超限禁止发布。未作大型模型性能保证。

生产注册先实际验证12类独立解析及真实adapter归一化：偏心/无偏心、沉降双工况、给定转角、全给定、释放、混合杆梁、支座力偶、独立组、局部/全局均布、自重；任何校准失败均不能广告规则。实施与最终测试状态见[生产note](../implementation-notes/M22-diaphragm-production.md)。Linux只做静态类型检查，未声称实际Linux隔离、云/S3或完整数据库/浏览器验收。
