# Equal生产接线验收样例

六组合成SI模型通过真实PostgreSQL/RLS、冻结plan、Windows安装包隔离Worker与原子结果发布：轴杆荷载分配、非零沉降双工况、全给定位移、端释放、混合frame/truss和自重。完整模块范围、JSON请求和操作命令见 [生产说明](../../docs/equal-production.md)。

`*.context.json` 是实际Worker收到的纯数据上下文，不含数据库凭据；`*.database.raw.json/fields.jsonl/header.json` 与观察回执来自真实子进程及已发布结果。`*.isolated.*` 是相同冻结上下文经安装包Windows runner的后续重放；`*.cli-bundle.json` 是安装包通用solve-model CLI生成的共享Bundle，后两者不重提数据库任务。

独立期望：轴杆k=1000/2000N/m、F=300N，共同u=0.1m、支座-100/-200N、约束-200/+200N；a0沉降0.2m时u=(F+200)/3000，F=300/-150对应1/6与1/60m。固定b0=0.05m时缩减DOF为空、零次分解，slave仍无物理支座反力。释放悬臂共同UY=-0.095m、RZ=-0.135rad，释放端内部转角-0.1425rad、端弯矩0；混合杆梁轴向共同u=0.1m。自重算例EI总和3000Nm²、P=-900N、均布总q=-3000N/m、L=1m，u=P/(3EI)+q/(8EI)=-0.225m。

数值比较1e-11相对量级，质量检查使用冻结的M11默认policy。支座反力和constraint_force/moment使用不同mask；约束乘子和原DOF/方程保留在私有raw。通过数值检查不表示规范设计验算。

[replay.json](replay.json) 保存实际观测和数值文件hash；[acceptance.json](acceptance.json) 保存本子阶段完整普通回归与真实PG专项的JUnit/运行时、安装/静态/前端及源码pin。旧Equal离线回执在 [equal](../equal/README.md) 保留历史版本，未用当前pin覆盖。M22整体仍PARTIAL，楼板/Body及3D MPC不在本次范围。
