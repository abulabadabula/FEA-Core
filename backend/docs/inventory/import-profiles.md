# 导入 profile 与属性服务

版本：frontend-importer/1；canonical fea-model/1.0。API 尚未提供导入 route；可通过 Python `import_document(bytes, profile)` 或 `fea import-model` 离线运行。

## 责任与追溯

ImporterResult 包含原文 bytes、原文 SHA-256、profile/converter version、SI normalized draft bytes、完整时的 CanonicalModel、定位 issues 和 `(source pointer, canonical entity ID)` mapping。未知字段保留原文并发出 error，禁止静默赋予计算语义。超过大小、重复 JSON key、非法 JSON/数值/引用会明确失败。canonical 通过只说明结构契约与引用，不等于稳定性/分析能力通过。

原文件的所有名字、type/source/createdAt、几何 dimensions 都在原文冻结；转换后的计算字段放 normalized draft。规范元数据不嵌套整份来源，避免把来源格式和计算契约混为一体。数据库正式冻结与权限由 M05/M06 实现。

## Profile

| profile | 版本/输入 | 特点 |
| --- | --- | --- |
| frontend-fea2d-v1 | Model2D version=1 | XY；内嵌 frame/area 属性；无 definitions 时不创建默认 DEAD |
| frontend-fea3d-v2 | Model version=2 或 `{model,library}` | 需要材料/截面库；坐标 Z-up；端释放 local、支座 global |
| frontend-fea3d-legacy-v0 | points/lines/faces | 只迁移明确几何，保留属性/支座语义缺项；不自动生成荷载/自重 |

旧 v2 缺 massSources/functions/loadCases 时按“没有定义”保留为空，不创建分析。旧 geometry 未赋 section，不产生可运行规范模型。3D 未给 library 时给 `PROPERTY_LIBRARY_MISSING` 和引用问题，保留几何草稿。

## 单位与轴

| 来源 | 规范值 |
| --- | --- |
| 2D E kN/m² | ×1000 Pa |
| 3D library youngsModulus MPa | ×10⁶ Pa |
| 2D A/I | 原 m²/m⁴；I → Iz |
| 3D area/Ix/Iy | ×10⁻⁶ m² / ×10⁻¹² m⁴ |
| 3D Ix / Iy | 几何 Ix → 梁 Iy，几何 Iy → 梁 Iz |
| 3D rotation degrees | ×π/180 rad；I→J 轴右手方向 |
| 节点 kN、kN·m | N、N·m，分别存 force/moment |
| frame kN/m | N/m；当前源格式为 global |
| area kN/m³ | N/m³，保持 body_force；不提前乘厚度 |
| shell kN/m² | N/m²，保持 surface_traction；不是渲染三角网格 |
| density kg/m³ | 不变；不当重量密度 |
| 动态 points ordinate × scale | ordinate 无量纲，scale m/s²；不额外乘 g |

所有对象的坐标、节点连接顺序、模式/工况/组合引用、质量源和函数都迁移；全局重力方向不从旧文件猜测，gravity 保留 None，由 M07 根据实际分析请求判断是否缺项。全局节点转动支座不会变成局部梁端释放。2D RZ 有效性与混合 DOF 留给 M07。

梁宽度取局部 y、高度取局部 z；非正方形 200×300 mm 对应 Iy=0.00045 m⁴、Iz=0.0002 m⁴；90° 转换为 π/2，但不交换截面属性。这里验证的是导入映射，完整旋转梁数值基准必须由 M10 验证。

## 材料与截面

G 服务：`domain.sections.shear_modulus` 返回显式 G，或在 ν 已知时返回 E/[2(1+ν)]。不给 2D frame 猜 ν/密度。可选 backend 扩展 `shearModulus` 的单位为 MPa，若同时提供则检查一致性。

`circular-sections/1` 只推导实心圆/圆管的 A、Iy、Iz、J，输入输出 SI。圆 J=πD⁴/32；圆管 J=π(D⁴-d⁴)/32；d=D-2t。与库中 A/I 比较相对容差 1e-9（序列化几何属性一致性，不是数值求解容差）。禁止非圆截面用 Ix+Iy。独立解析公式测试容差 1e-14。

其他截面默认 `SECTION_PROPERTY_MISSING`。可通过明确的 backend 属性扩展提供 J：

```json
{"torsion":{"J":12000000,"unit":"mm4","source":"项目确认的截面计算书/版本"}}
```

这是 backend importer 扩展，当前前端未提供编辑 UI。要求正值、单位、非空来源；不替用户认定该来源已被工程审查。圆截面若显式 J 与几何冲突也拒绝。非对称截面后续仍需由 M07/M08/M10 核对 formulation、Iyz/主轴/剪心等需求，不因提供 J 就自动支持求解。

当前严格规范模型要求每个 frame3d section 有 J；库中未使用但缺 J 的截面也使导入保留为草稿。完整原库仍保留，不自动删库项目。后续 M06 的草稿/发布与 M08 计划服务可细化按实际使用截面的检查；不能静默升级本次 schema。

## 待验证

没有真实用户导出或个人求解代码。fixtures 来自真实源字段，但均为 synthetic。未验证数值刚度、变换、分析网格、动力/组合算法、数据库、权限、Linux；这些能力不发布。
