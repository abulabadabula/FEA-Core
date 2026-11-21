# 三维截面输入与来源（R03）

共享材料/截面库仍用于 PDF、二维和三维工作区。材料 E 用 MPa，密度用 kg/m³；
截面 A 用 mm²，库 Ix/Iy 和 J 用 mm⁴，几何尺寸用 mm。三维模型坐标保持 m。
前端库 Ix 对应梁局部 Iy，库 Iy 对应梁局部 Iz；主轴旋转在构件左侧属性输入，
前端为 degrees，canonical 为 rad。二维定义中的 E 仍采用既有 kN/m² 边界。

非圆截面通过现有 Define Section Properties 或库中双击 Edit Section Properties 输入：

```json
"torsion": {
  "J": 100000000,
  "unit": "mm4",
  "source": "合成示例的显式给定值，不是本项目矩形截面计算器",
  "method": "explicit",
  "version": "section-input/1"
},
"shear": {
  "Ay": 10000,
  "Az": 12000,
  "unit": "mm2",
  "basis": "effective_includes_shear_correction",
  "source": "合成示例的显式有效面积，不是规范默认值",
  "method": "explicit",
  "version": "section-input/1"
}
```

两组都是可选编辑数据；缺 J 的旧项目仍可打开和修改，但不能发布缺属性的三维分析模型。
J 的数值/单位/非空来源必须一起给出。程序不将 Ix+Iy 当作一般截面 J；
仅原有圆/圆管 `circular-sections/1` 使用已验证解析几何关系，显式输入须与圆几何一致。
本步没有新增矩形、开口截面或任意形状 J 计算器。

Ay/Az 是已经含修正的有效剪切面积，必须成对、正数、有限且带 basis 和来源；
程序不补 5/6、不重复乘修正系数。它们可保存在 EB 截面上，不会自动改变梁理论。
在三维左侧实体面板选择 Beam theory，然后 Apply Properties，才将构件显式改成 Timoshenko。
后者需要已启用 `native-connected-3d`；审阅计划时使用与验证相同的
`compiler.constraint_policy="spatial_rigid_3d"`，冻结进原有计划，走同一 Worker/发布/查询路径。

导入到 canonical 后，E/面积/惯性/J 分别仅换算一次到 Pa/m²/m⁴，Ay/Az 到 m²；
新增 `torsion_source` / `shear_area_source` 保留 method/version/source 和原输入 unit。
来源内的 mm4/mm2 描述输入单位，canonical 数值本身始终是 SI。
旧 canonical 数据不带这两个字段时，序列化省略空值，不要求改写旧模型或补造引用。
旧前端 torsion 对象可省略 method/version，导入器明确使用 explicit/section-input/1。

截面几何变化会清空编辑表中的 J/剪切面积来源，避免沿用不再对应的给定值。
三维撤销/重做同时保存模型与不可变库快照，导入包含库的项目是一个原子历史步骤；
JSON 导出、localStorage 保存、重载和后端冻结源文/library_snapshot 都保留新增属性。
修改来源会改变新模型的 hash；已发布结果继续绑定自己的原 revision/plan。

当前梁模型只表示给定主轴下的非耦合截面响应，不包含翘曲、剪心偏移或一般非对称耦合。
库的 L-Section 只计算几何轴 Ix/Iy，赋给三维分析会定位拒绝；可另用 Custom 截面输入有依据的
主轴惯性与旋转。本步不自动计算或猜测角钢主轴。

这些输入不修改物理 A、厚度、密度、自重或质量；逐构件有效刚度另按既有
[Timoshenko/有效刚度契约](effective-stiffness-timoshenko.md) 明确给出。
