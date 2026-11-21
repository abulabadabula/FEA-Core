# 自有三维内核第四、第五步：质量/模态、二阶与反应谱

2026-10-30 实施，2026-10-31 继续验收。用户要求只继续自有三维内核。
本次新增10个应用源文件；既有251个应用源文件与上一阶段冻结清单字节一致。
未修改 selfcode、Pynite 实现、前端、API/数据库/Worker 或依赖锁。

## 实现与边界

- `domain/advanced3d.py`：独立不可变请求/结果，不混入静力 ResultBundle。
- `native/advanced3d/mass.py`：密度/节点/荷载投影质量，重复自重与负投影拒绝；
  梁弹性段集中平动质量、面质量形函数积分、刚性端区线动能积分。
- `modal.py`：同一MPC变换K/M、奇异M倒数特征问题、独立质量秩检查、正定性、
  正交性、特征残差、完整重根组、参与/有效质量及表示/可激发质量区分。
- `pdelta.py`：空间EB初应力迭代、线性轴力场几何刚度、完整端释放凝聚、
  荷载步及双收敛准则、失稳拒绝、不收敛诊断历史、组合逐一独立求解。
- `responses.py`/`spectrum.py`：先恢复带符号模态响应及支座合力/层间差，
  再逐标量SRSS/CQC及SRSS/ABS方向组合；周期/加速度单位、外推与覆盖率显式。
- `api.py`/`__main__.py`：冻结编译输入上的实际Python/JSON CLI，依赖和运行源哈希；
  新文件输出、失败不写成功结果、分阶段取消检查。
- [契约与理论来源](../docs/native-advanced-3d.md)、[ADR](../docs/adr/0016-native-advanced-local-kernels.md)。

本地内核子阶段不等于生产能力开放；HTTP计划/Worker/raw/归一化/query仍需独立接线与
真实PG验收。总体M25/M26/M27为PARTIAL。模态默认600、最高1200约化DOF，尚无大型稀疏
模态；二阶只验证EB框架，不含壳几何刚度、Timoshenko二阶、单向杆或初应力模态。
反应谱无缺失质量修正、静力±谱设计包络或墙肢谱截面合力接口。

## 验证

47项专项通过：悬臂单/多点质量解析频率、刚度/质量缩放、Timoshenko柔度、
刚性楼盖偏心质量、刚性端区动能、CST/Q4质量一阶矩及各面单元模态/谱恢复、
重根/无质量DOF/机构/非零支座/预算拒绝、CQC独立Lyapunov协方差对照、
零/极小阻尼、SDOF谱响应与加速度单位、方向组合、模态依赖/覆盖/周期拒绝、
梁柱二阶解析解与1/4/8单元收敛、端释放、独立二阶组合、失稳/不收敛/取消、
实际JSON CLI往返及拒绝覆盖输出。

完整普通回归：2042项中2041通过，1项既有Windows CPU限额测试在触发限额后
缺少grandchild.pid文件。随后独立复验整个进程模块10项全部通过。保留原始完整
JUnit和单独复验JUnit；不能描述为2042项单轮全绿，未修改范围外的Worker实现或测试。
Ruff/格式263文件及Windows/Linux严格mypy各261源文件通过。

完整普通回归及无Pynite非editable安装回放的最终结果以
`examples/native-advanced/acceptance.json` 为准；未执行的验证不能按旧阶段证据计入。
安装回放脚本为 `scripts/replay_native_advanced3d.py`，覆盖悬臂、三层框架墙、刚性端区
三组；它是独立Python CLI子进程，并非应用Worker隔离发布。

最终三组无Pynite非editable安装回放均通过，CLI与直接Python输出一致。
wheel/安装目录的261个应用源文件均与冻结源码逐字节一致；既有基础依赖环境复用，
只重装应用包。框架墙UX/UY可激发质量覆盖率约0.97844，刚性端区版约0.97787；
两组UZ约0.55，示例未激励UZ，不能把横向覆盖率当作竖向覆盖率。
输入、结果、独立schema、完整JUnit、单独复验及验收回执保存于
`examples/native-advanced/`。本地数值子阶段READY_FOR_REVIEW，整体模块继续PARTIAL。
