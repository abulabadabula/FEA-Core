# M22 Equal：二维离线契约与数学

本页描述2D `frame2d`/`truss2d` 的 Equal 离线数学入口。必须选择 `CompileSettings.constraint_policy="equal_2d_offline"`；普通编译默认仍为 `reject`。`fea equal-capabilities` 返回该离线接口的范围，该入口不创建生产计划、Worker或发布结果。新增生产路径使用独立引擎与 `equal_2d` 策略，见 [生产接线](equal-production.md)。XY diaphragm、Body、plane/shell混合、3D和组合不能通过此入口求解。

专用 `EqualSolveRequest`/`equal-solve` 入口默认填入离线策略；普通编译/API的默认值仍是reject。若请求显式提供compiler对象，应包含该策略，否则按普通默认值拒绝。

## 编译与施加位置

原节点与活动DOF索引保持不变。约束按ID、DOF及节点ID稳定排序；每条方程为 `u_secondary-u_primary=0`，第一个节点仍是用户指定primary。Equal连通分量通过独立森林表示。重复、逆向重复、环与其他冗余明确拒绝；失活DOF、同节点、空/重复DOF、同组多个物理支座也拒绝。相同给定位移的多个支座仍属冗余，不擅自决定如何分配反力；不同位移报 `MPC_PRESCRIBED_CONFLICT`。

无支座的分量对应一个q列；含唯一支座的分量全部进入常量u0。没有增加物理支座、弱弹簧或penalty。原DOF map只记录实际支座，因此被约束到支座的slave不会变成支座。

编译器只产生 `EqualReduction` 和可追溯plugin hash；实际稀疏变换仅在离线native求解处执行一次：

```text
u = T q + u0
Kr = T.T K T
fr = T.T (f - K u0)
Kr q = fr
```

`K/f` 是原组装系统，不先应用一次边界条件再重复变换。多工况共用一次缩放稀疏LU，各工况均含同一 `-K u0`；非零沉降下不能简单按荷载系数缩放位移。全给定位移时q为空、无需分解。实际变换K的秩/条件与残差检查负责识别机构，不能以普通“仅支座”刚体筛查替代。编译报告保持 `analysis_ready=false`、`stability_checked=false` 并提示必须实际求解。

`transform_square(A,reduction)` 供未来独立组装的质量矩阵使用，返回稀疏 `T.T A T`。静态u0不改变质量矩阵；本接口未实现质量源、质量组装、时变给定位移或模态分析。

## 力、端释放与平衡

约束行矩阵C采用上述secondary减primary的符号。输出约定为

```text
K u = f + r_support + C.T lambda
```

lambda为对secondary施加的约束作用，和某些能量泛函中拉格朗日乘子的符号相反。独立森林从唯一支座或自由代表根开始累计原残差，唯一恢复各行lambda；物理反力只留在原支座。成员端作用、释放端内部位移及沿杆采样均从原局部系统恢复，不能把slave位移或释放端转角填零。

不共点的全局UX Equal只是指定分量相等，不能当作刚臂。它可能通过约束作用提供力偶；全局力矩检查包含该约束作用。未来含偏心楼板必须明确位置/RZ关系，不能把本Equal能力当作已实现楼板。

## 独立检查与限制

`equal-check` 从冻结源模型重新计算三点EB/轴向形函数积分、释放凝聚、荷载与原系统K；对照原K、变换K、原成员刚度/荷载、兼容性、展开映射、`C.T lambda`、物理反力、原系统平衡、能量/虚功和成员采样。复用M11质量指标的绝对量纲下限和相对warning/failure阈值，数值通过不代表设计校核。请求、源revision、compiled/model map与实现hash不符会拒绝，结果向量/矩阵/构件元数据篡改不能得到passed。

原raw保持 `quality_certified=false`、`publication_ready=false`；独立check另存报告。离线进程不声称执行Worker Windows Job Object隔离。实际API可返回显式离线编译数据，该策略不能用于生产计划。普通native/Pynite/plane adapter与普通native kernel仍拒绝Equal；生产只由独立 `native-equal-2d` 引擎处理，见 [单独契约](equal-production.md)。

资源限制：50000原活动DOF、32工况、100000成员采样、1000000保守质量工作量（工况×单元×max(1,荷载数)）、64MiB raw。请求读取10MiB，policy读取1MiB；重复JSON键与非有限数值拒绝。限制是防止过量离线请求，不是大型模型性能承诺。

## 重放

在backend目录使用现有非editable安装，不创建阶段虚拟环境：

```powershell
.\.venv-m20-installed\Scripts\fea.exe equal-capabilities
.\.venv-m20-installed\Scripts\fea.exe equal-solve examples/equal/settlement.request.json
.\.venv-m20-installed\Scripts\fea.exe equal-check examples/equal/settlement.request.json --result examples/equal/settlement.raw.json
.\.venv-m20-installed\Scripts\python.exe scripts/replay_equal.py --python .venv-m20-installed/Scripts/python.exe
```

最后一条命令会重写该目录的合成示例回执；raw的实现hash与当前安装必须匹配。独立解析值、运行记录及文件hash见 [replay.json](../examples/equal/replay.json)，阶段状态见 [M22 note](../implementation-notes/M22.md)。
