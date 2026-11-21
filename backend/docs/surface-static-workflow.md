# 当前面静力输入与结果工作流（R06）

2026-11-04。复用既有原生引擎、冻结revision/plan、持久job、隔离child、独立质量检查和原子发布。几何绘制/渲染不构成分析网格或计算通过证明；当前验收状态见[执行状态](../../plans/native-completion-2026-11-01/EXECUTION_STATUS.md)。

| 前端行为 | 当前实际单元 | 物理局部DOF | 应力采样 |
| --- | --- | --- | --- |
| 2D plane-stress / plane-strain | CST三角形或全积分Q4 | UX、UY | 形心1点 / Gauss4点，全局XY；plane strain保留SZZ |
| Membrane | CST / 全积分Q4膜 | u、v | 1 / 4点，局部轴、top/bottom |
| Plate-Thin | 矩形Kirchhoff–Adini | w、rx、ry | 9点，局部轴、top/bottom |
| Shell-Thin | Q4膜 + 矩形Adini | u、v、w、rx、ry | 9点，局部轴、top/bottom |
| Shell-Thick | 凸平面Q4膜 + MITC4 | u、v、w、rx、ry | 4点，局部轴、top/bottom |

各实体分别编译，不从四节点外观推断相同壳理论。三维请求显式使用`planar_surface_cartesian`，支持Cartesian XY/XZ/YZ平面及面内转动/反向法向；Adini仍限矩形，三角形只提供膜行为。共节点空间EB梁与已验面行为使用同一系统。悬挂边/非匹配连接、任意斜面/翘曲、三角板弯曲、纯Membrane+Plate-Thin混合无相应能力规则，不自动tie/细分/添加钻转。

左检查器编辑材料引用、behavior、厚度；三维共享面截面修改会影响全部引用实体。Define/Assign继续使用现有工作流，右Properties只放库。保存、JSON导入导出、undo-redo和显式Multiple复制保留新字段。旧无新荷载选项的项目仍按全局牵引解释。

## 荷载边界

- 2D Area的`values=[bX,bY,0]`为全局XY体力密度**kN/m³**，唯一边界转换乘1000成为N/m³，再由单元积分厚度；不是板面压力。节点矩仍为kN·m、梁分布力为kN/m。
- 3D Shell旧`values=[qX,qY,qZ,0,0,0]`为全局牵引**kN/m²**。可选`kind="surface_traction"`、`coordinateSystem="global"|"local"`显式选择牵引坐标；省略两者保持旧语义。
- 法向压力用`kind="normal_pressure"`、`coordinateSystem="local"`（或省略坐标）、`values=[p,0,0,0,0,0]`，单位**kN/m²**。p正沿负有序法向，负值反向；反转节点序改变全局压力方向。额外非零分量/全局pressure/错误坐标明确拒绝，不能把p误当qX。新选项只适用于shell目标，不扩展节点/梁荷载坐标。
- 0→1为局部x，x与0→末节点叉乘为法向n，局部y=n×x。左侧显示有序轴；局部牵引和压力绘图先转换到全局，按实际全局非零分量分别画符号，保留原输入语义。显示箭头为示意，不改变数值荷载。
- 膜只接受面内牵引/重力，薄板只接受法向牵引/压力/重力；原始分布荷载逐项检查，不允许抵消掩盖不适用荷载。即使共节点接梁也不改变该面荷载的运动空间。自重须显式密度和SI重力向量，仍为rho*t*g，不默认添加g或密度。

## 正式结果

前端请求按模型behavior选择实际字段：二维plane stress/strain；膜N/m；薄板弯矩N·m/m、剪力N/m；完整壳膜/弯/剪；面应力Pa。没有的字段不靠零填充产生。物理DOF缺失保留`null/availability=false`，共享梁只增加其实际DOF，并不赋予壳虚假钻转刚度。

结果表可按case、实体、分量查询并有界分页，显示真实`point_index`、自然坐标、全局位置、top/bottom、topology/formulation及冻结local_axes。压力反向、旋转局部轴或编辑当前模型不会重标记历史结果；旧版本提示和冻结revision始终保留。应力是原始积分点采样，不默认跨材料/单元平滑，不宣称采样极值为连续场全局极值。上下表面为N/t±6M/t²；薄板剪力为原Adini弯矩平衡导数，厚壳为MITC4剪切恢复，两者不混用。

## 验证数据与边界

`tests/r06_cases.py`只使用JSON和初等公式生成合成验证模型。单位方形E=1e7Pa、t=.1m，二维nu=.25：均匀sigma_x=F/(bt)下plane stress的eps_x=sigma_x/E、plane strain的eps_x=(1-nu²)sigma_x/E及sigma_z=nu*sigma_x。三维nu=0的膜均匀牵引端位移qL²/(2Et)，恒端矩梁壳条带位移−ML²/(2(D+ΣEI))，D=Et³/12。薄板压力端位移−pL⁴/(8D)；单元MITC4条带以独立能量`D theta²/2 + S(w+theta/2)²/2 + p w/2`的驻值检查，S=(5/6)Gt。该单元离散基准不宣称完整连续厚板解。

既有独立patch、厚度缩放、Navier网格收敛、膜/板荷载合力合矩与局部变换回归继续运行；未修改单元理论、精度容差或资源预算。当前验证仅Windows本地小模型，R02组合长会话访问冲突仍PARTIAL，Linux运行/完整平台/工程规模另验。详细几何和理论边界见[平面几何](native-planar-surfaces.md)、[四类面行为](native-surface-behaviors.md)。
