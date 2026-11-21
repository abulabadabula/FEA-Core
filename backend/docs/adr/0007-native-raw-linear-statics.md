# ADR 0007：稀疏二维内核与 raw 计划边界

日期：2026-10-23。状态：已本地实施，待项目审阅。

M09 必须交付可计算的 truss/frame 内核，但 M11 的共享后处理/认证尚未存在。M08 原先要求每个 plan 固定非空 postprocessor_version，若填假版本会混淆数值恢复与认证责任。

为 capabilities/plan 增加显式 result_stage，raw 阶段固定实际 recovery_version 与 fea-native-raw/1.0，postprocessor_version=null；未来 certified 阶段必须固定共享后处理版本和 fea-result/1.0。legacy 默认字段条件省略，M08 hash 不变。NativeAdapter.normalize_results 明确 POSTPROCESSOR_UNAVAILABLE，不能返回一个未经认证的 quality=passed。

使用 float64 COO/CSR/CSC、Jacobi 缩放与一次 LU 多 RHS，局部矩阵最多 6×6；不默认 dense、不求逆、不加弱弹簧。局部 RZ 释放同时凝聚 K/f、恢复内部转角并保留所有恢复数据。无刚度的自由节点旋转失败，只有显式物理上无关的 gauge 才允许给定位移。

增加真正的 truss2d 元素/截面，纯 truss 仅 UX/UY，混合节点共享平移。Frame2D 空释放字段不参与序列化，既有 canonical bytes/hash 和旧 compiler 输出不变。全局轴向 truss 分布力仅在源向量叉积精确为零时清除旋转舍入，不删除实际横向荷载。

非零给定位移下，linear_add 必须保持仿射基线系数和为 1，否则拒绝。离散 condensed_nodal 能量不是 UDL bubble 的完整物理能量证书。稀疏条件估计是下界启发式诊断，不能独立证明稳定；失效分解/零刚度/非有限/残差/平衡分别检查。

生产 allowlist 需显式 native-2d；安装 pins、实际解析验收与源码/证据 hash 共同门控。没有全局分解缓存、内存任务仓库、HTTP 求解或越过 M13/M14 的 Worker。默认预算冻结，完整时间/RSS/线程/取消执行留给独立进程。实际数值范围、误差和未验证项见 M09 note。
