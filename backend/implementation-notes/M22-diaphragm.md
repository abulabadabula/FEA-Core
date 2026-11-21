# M22 偏心XY diaphragm离线子阶段

日期：2026-10-27。状态：本子阶段 **READY_FOR_REVIEW**，非ACCEPTED。M22整体 **PARTIAL**，Equal生产子阶段保持READY_FOR_REVIEW；楼板生产及Body仍未实施。

## 实际交付

显式 `diaphragm_xy_2d_offline` 策略和三个CLI入口实现二维frame/truss的XY刚性组。源模型用 `DiaphragmDefinition` 指定XY及现有参考节点；原活动UX/UY/RZ必须存在，约束只关联组内UX/UY，已有从节点转角保留独立。参考坐标、偏心、方程、支座行与稀疏仿射映射保存在冻结编译数据中。默认reject和旧payload省略None规则保持，没有迁移或新HTTP路由。

约束为uxs=uxr-dy*theta、uys=uyr+dx*theta；以三个缩放刚体坐标和小型支座系统检查秩/一致性，QR/solve产生T和非零u0。重复、冗余支座、矛盾、重叠/循环组、失活DOF、退化跨度及非共面输入拒绝，不删方程、不加弱弹簧或虚拟支座。多个组可互不重叠。只在专用数值层施加一次；原K/f组装、缩放稀疏LU、成员释放和恢复复用现有内核。

物理反力与C.T*lambda分别恢复，几何力臂产生参考点约束矩；原节点/DOF与物理支座不变。M25可复用T.T*A*T并保留偏心质量耦合，未实现质量组装或模态。

检查器由原源坐标独立重建C，核对CT、Cu0、基维数、支座行、展开和运动学，独立三点EB/轴向积分及释放消元重算K/f；检查原/变换K、源/成员荷载、约束动作、物理反力、原系统平衡、能量/虚功、内部合力/矩与成员场。既有Equal的成员输入检查提取到affine_members共用，数值公式与Equal指标名保持。raw始终未认证/未发布，另存独立check；不构造生产RawResult或假Bundle。

普通native、Equal生产、plane、Pynite adapter及普通kernel显式报DIAPHRAGM_OFFLINE_ONLY。新feature无生产规则，实际API显式编译可返回数据但不能创建plan/job/artifact/result。3D同Z输入仍不支持，非法非共面XY专门诊断；未碰Pynite engine或自有3D代码。

## 最终验证

- 完整普通1287 passed（JUnit155.629秒），0失败/错误/跳过；含49个新楼板测试和88个既有Equal专项。补充混合前1286完整、136楼板/Equal针对和混合独立参考单项也通过，最终全套包含所有新增测试。
- 真实PostgreSQL17.11专项144 passed（334收集/190明确deselected，JUnit669.621秒），0失败/错误/跳过。含楼板API6、Equal生产及M07/native/Pynite/全部既有Worker/plane/mesh/共享后处理；不代表全数据库或browser重跑。run-54f3bc3569f74c2c9c27be774872c515 exit0/未超时/stopped/data removed，postgres0。早期新6项16.11秒通过，回执另存。
- 9组实际安装包CLI解析/独立检查、7类拒绝及伪造结果拒绝通过；无楼板生产/Worker隔离声明。包括两种偏心、参考转角、从节点沉降双工况、全给定、支座力偶、释放端、坐标变换和混合frame/truss。
- 195源双目标strict mypy、Ruff check/format（310 Python文件）、177schema/44路径/212TS、67包锁和base31/full52非editable安装通过，195源与workspace字节一致。70前端+5API示例/local构建通过；实际已有native隔离子进程与Pynite回归通过，Linux目标仅静态。
- 源树`sha256:144e506e3df52550fb078642aae88326652ce68f05985f029e467ba81e64484a`。完整JUnit、实际API观察、安装/静态/前端与数值文件hash见[永久回执](../examples/diaphragm/acceptance.json)。[数学与契约](../docs/diaphragm-xy.md)及[可重放算例](../examples/diaphragm/README.md)已落盘。

## 实施中发现

strict mypy初次报告小函数/集合标注及局部变量类型重用，均修复。新增拒绝测试在unused-import清理后缺少后续使用的导入，恢复导入后通过；没有改物理期望。安装包非共面合成样本最初G=500、nu沿默认0.3，与E=1000不一致，被schema正确拒绝；显式nu=0后进入目标非共面检查，未放宽材料验证。样例/辅助脚本分步写入期间的一次style观察不代表最终style结果。

## 剩余范围

下一仍为楼板生产接线/冻结plan/Worker/发布，再Body及明确混合连接。此阶段无重叠组、Equal混用、plane/shell/3D MPC、源/派生组合或包络，没有Penalty/接触/非线性。离线CLI不是Windows Job Object隔离验收。

3D继续PyniteFEA3.2.0，自有3D/M24延期；G1/G2与Linux实际隔离、目标云/S3及其他历史未验范围保持。旧Equal/M21回执保留历史pin。复用现有安装环境，未新增阶段venv、commit/push/deploy。
