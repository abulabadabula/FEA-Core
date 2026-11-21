# 自有三维内核第四、第五步：本地数值接口

2026-11-06 current R11-S2 update: modal analysis is now an opt-in [production backend](modal-production.md), verified through real PG/frozen plan/isolated child/independent quality/atomic publication/query, installed Worker, spatial mesh and recovery. Spectrum and P-Delta production services remain unimplemented. Overall R11 is PARTIAL for minimum UI/browser acceptance. The dated local-only statements below record the earlier stages.

## Historical local/S1 record

2026-11-06 R11-S1 update: the local modal API/CLI now freezes explicit modal inputs
and requires a separate [independent modal quality gate](modal-quality.md) before
returning modal output or passing it to a local spectrum. This rebuilds K/M/T and
checks raw shapes, scalar metadata, lowest/repeated modes and mass coverage.
Production modal plans, Worker publication/query, SDK and UI remain unimplemented;
R11 is PARTIAL. The earlier numerical scope and historical evidence below remain
separate from this increment.

2026-10-30。实际范围是质量/模态、空间 EB 初应力二阶及反应谱的**可运行内核子阶段**。
模块为 `fea_backend.solvers.native.advanced3d`，契约为 `domain/advanced3d.py`。
复用现有 canonical 编译、梁/壳弹性装配、有效刚度、刚性端区及空间 MPC；不依赖 Pynite。

这里的结果是 `fea-native-advanced3d/1`，不是静力 `ResultBundle`。
现有 HTTP 计划、Worker、数据库结果查询与生产 capability **没有开放这些新分析**。
因此 M25/M26/M27 总体仍为 PARTIAL；不能将本地内核验收等同生产全链路验收。

## 调用与冻结输入

```python
from fea_backend.domain.advanced3d import AdvancedDocument
from fea_backend.solvers.native.advanced3d.api import analyze

document = AdvancedDocument.model_validate_json(request_bytes)
result = analyze(document)
result_json = result.model_dump_json(indent=2)
```

```powershell
.venv/Scripts/python.exe -m fea_backend.solvers.native.advanced3d `
  examples/native-advanced/cantilever.request.json output.json
```

输出必须是尚不存在的新文件。失败不写成功结果；P-Delta 不收敛返回错误及诊断历史。
也可对已编译的 `AnalysisModel` 调用 `api.run(model, AdvancedRequest)`。
`cancelled` 回调在阶段/方向/二阶迭代之间检查；正在执行的单次 LAPACK 调用不支持中途打断。

请求含 canonical 静力模型、revision UUID、显式 compiler policy 和独立的 `analysis`。
compiler 要求 `constraint_policy=spatial_rigid_3d`；面单元使用现有已验证的 shell policy。
模型仍通过原编译器验证，不把尚未支持的 canonical ModalCase/SpectrumCase 偷换为静力工况。
质量/模态定义位于独立 analysis 对象，反应谱明确依赖该次计算的模态；P-Delta 引用模型中
已有静力工况/线性荷载组合的**荷载定义**，逐组合从零状态求解。

输入哈希包含完整 compiled model、质量/求解参数及版本，顶层另绑定实际运行源代码哈希。
模态对象也记录运行源哈希；不同模型、质量、编译/MPC/网格、参数或运行源不得复用到谱计算。
无持久化缓存，也无跨 revision 自动复用。

## 质量与模态

- 显式选择材料密度、自定义物理节点质量、或荷载投影换算，可组合附加质量。
- 荷载换算必须提供全局单位投影向量和正的 `gravity_m_s2`；使用有符号点积/g，
  拒绝反向贡献，不取侧向荷载绝对值；节点力矩不能推断成点质量。
- 密度质量与被选择模式中的自重重复时拒绝。每项贡献记录来源、目标、kg 和分配方式。
- 采用集中平动质量：弹性梁段两端各半；CST/Q4 面质量按 `∫ρtNi dA` 分配。
  仅作用于该 formulation 的真实平动子空间，不添加 drilling DOF 或虚假转动质量。
  薄板也使用节点平动集中质量，并非 Adini 一致质量；没有截面分布转动惯量。
- 梁的刚性端区按实际线段积分 `∫ρA B(r)ᵀB(r)ds`，包含偏心的平动—转动耦合；
  弹性段与刚性段不会重复。偏心连接臂本身不是自动新增材料体积。
- K/M 使用同一个精确 `u=Tq`，保留楼盖质量偏心与扭转惯量。非零支座位移暂不支持。
- 对 SPD 的约化 K 作对角缩放/Cholesky，求解倒数问题 `Mφ=μKφ`，有限 `λ=1/μ`；
  无质量转角由弹性平衡决定，不给奇异 M 添加小质量。独立检查 M 的秩，过宽频率范围
  导致有限模态不可分辨时拒绝，不能借此提高“质量覆盖率”。机构/自由刚体/失稳也拒绝。
- 振型最大物理平动分量取 +1；平动无量纲、转角 1/m，绝非实际位移。输出 Hz、s、
  广义质量 kg、XYZ 参与系数/有效质量，并检验特征残差和质量/刚度正交性。
- 分别报告模型表示质量、约束下可激发质量、已取模态质量。
  谱覆盖率分母为可激发质量；固定节点质量不会被暗中删除，也不充当可激发质量。
- 重根按完整频率组取模态；截断到组中间拒绝。重根振型的单列方向不保证跨平台一致。

当前为**有界稠密特征求解子集**：默认最多600个约化自由度，显式最高1200，模态最多256；
原装配仍受6000个物理DOF、2000单元、32静力工况限制。不是大型高层模型的稀疏模态能力。

## 初应力二阶（P-Delta）

`iterated_initial_force_eb/1`：直线空间 Euler–Bernoulli 构件，线弹性材料、小位移初应力法。
由当前轴向伸长及均布轴向荷载计算线性轴力场 `N(x)`，拉力为正；三点 Gauss 积分
`∫N(x)[v′²+w′²]dx` 构造几何刚度。荷载步内迭代 `(Ke+Kg(N))u=f`，同时检查
位移增量和更新后残差、正定性。支持当前空间 MPC、有效弹性刚度与刚性端区。

释放端对 `Ke+Kg` 和对应荷载一起凝聚，再恢复内部端转角。不能沿用弹性矩阵中
双铰弯曲块清零的简化，否则会丢失几何刚度。荷载组合每次独立求解，不能把求解后的
二阶结果按比例相加。超迭代/失稳不降级为静力，不修改荷载/支座。

输出节点位移、分开的支座/MPC作用、构件广义端力和每步收敛历史。
广义端力不是完整二阶连续截面力曲线；不对其套用未变形几何的静力整体力矩验收。
当前不含剪力墙壳几何刚度、Timoshenko 二阶、单向杆、塑性、共回转大变形，
也不含重力初应力状态上的模态/反应谱。输入这些尚未验证的单元组合会拒绝。

## 反应谱与组合

每条方向谱：周期秒严格递增、无量纲**伪加速度**谱值、显式 `scale_m_s2`，相乘得到
m/s²，绝不再乘一次 g。周期内线性插值，外推显式选 reject 或 constant。
各方向独立指定与该谱对应的常量阻尼，CQC 使用该方向的等阻尼假设。

先计算带符号模态响应 `u_n=φ_n Γ_n Sa(T_n)/ω_n²` 与等效惯性荷载，再恢复各响应通道，
最后逐标量组合。包含节点位移/转角、物理支座/MPC作用、支座全局合力/矩、构件端力、
壳积分点膜力/弯矩/剪力，以及已声明楼层监测对的相对位移/层间位移角。
基底合力和层间差必须先在每个模态内形成，不能相加支座峰值或相减位移峰值。

模态组合支持 SRSS 和等阻尼 CQC。令 `r=min(ωi,ωj)/max(ωi,ωj)`：

`ρij = 8ζ²(1+r)r^(3/2) / [(1-r²)²+4ζ²r(1+r)²]`。

代码使用等价缩放式避免极小阻尼平方下溢。零阻尼且频率分离退化为 SRSS；
重根/近重根要求正阻尼 CQC，拒绝有基底依赖的重根 SRSS 或零阻尼退化组合。
方向组合支持 SRSS、ABS；质量覆盖不足显式 reject/warn，未做缺失质量或刚性响应修正。

所有输出峰值无符号、不同分量不同时发生，`simultaneous_signed_vector=false`。
不允许进入原静力 ResultBundle、静力平衡验收或有符号 Linear Add。
尚无静力±谱设计包络、100/30 方向规则、规范谱生成及墙肢谱截面合力接口。

## 理论来源与独立验算

- [SciPy eigh 官方说明](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.eigh.html)：
  普通广义对称特征问题要求右侧矩阵正定；本实现用 SPD K 处理奇异 M。
- [OpenSees 反应谱说明及示例](https://opensees.github.io/OpenSeesDocumentation/user/manual/analysis/responseSpectrumAnalysis.html)：
  模态位移、响应恢复与后续组合的区分。
- [Altair 反应谱理论](https://help.altair.com/2021/hwsolvers/os/topics/solvers/os/analysis_response_spectrum_r.htm)：
  CQC 相关系数；本实现限定等阻尼。
- [CSI 分析参考手册](https://docs.csiamerica.com/manuals/etabs/Analysis%20Reference.pdf)：
  模态/方向组合及统计峰值的含义。此处不声称与 ETABS 完整功能等价。

独立基准包含悬臂尖端质量、Timoshenko 柔度、刚性楼盖偏心动能、表面质量一阶矩、
常轴力梁柱解析解及网格收敛。CQC 另用白噪声驱动振子的连续 Lyapunov 协方差核对，
不是复制同一相关系数公式生成期望值。实际执行记录见同阶段 implementation note/回执。
