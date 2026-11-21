# M03：前端导入器与材料截面库——代码生成提示词

阶段：P0；相对工作量：L（不是工期承诺）。

前置模块：[M02](./M02-domain-contracts-units.md)。

使用方法：把本文件完整内容交给能够访问仓库的编码助手。必须先读取 [公共提示词](00-common.md)、[Architecture.md](../Architecture.md)、[Agent.md](../Agent.md) 与 [开发计划](../DevelopmentPlan.md)。文件中的路径是建议归属，已有实现优先复用。

## 任务目标

请实际完成以下范围，并遵守公共提示词。把当前 2D/3D 前端 JSON 转换为完整、可追溯的规范模型，补齐明确可计算的材料/截面服务。

## 代码归属

preprocessing/importers/、domain/sections/、application/property_library/、tests/contracts/importers/、examples/source/；参考真实 frontend model.ts、projectStorage.ts 和 sectionGeometry.ts。

## 接口与数据责任

ImporterResult(source_hash, profile_version, canonical_model, issues, mapping)；材料/截面 snapshot，geometry-property calculator 版本；缺字段以 Issue 表示，不猜测补值。

## 实施步骤

1. 实现 frontend-fea2d-v1、frontend-fea3d-v2 与受控 legacy profile；3D 同时读取 model 与 library，缺 library 给可定位诊断。支持导入旧几何草稿但不使其自动可计算。
2. 按现有混合单位转换全部字段；保留原 JSON、原数值/单位和转换版本。frame rotation 原为 degrees；2D area 为体力；3D shell 为全局面牵引。
3. 校验截面 Ix/Iy 的真实几何轴到梁 Iy/Iz 的映射，用非对称尺寸矩形算例防止轴交换。截面数据库/形状计算器输出来源和单位。
4. 第一步只为数学公式已验证的形状提供 J，例如圆/圆管；其他截面可要求显式 J 或后续经过验证的几何公式。一般截面不得用极惯性矩代替 J。
5. 材料各向同性 G 可由 E/ν 得出，同时输入时检验一致性；密度不明时保留缺项，只有请求需要自重/质量时阻断。
6. 迁移 load cases、combinations、functions、mass sources 和 entity references；不能自动创建新荷载或开启自重。未知字段保存为来源或明确拒绝，不能无报告丢失。

## 必须通过的验收

- 2D E=200e6 kN/m² 与 3D E=200000 MPa 都得到 2e11 Pa；截面 mm²/mm⁴ 分别转换。
- 3D 原模型只传 model 会报告材料/截面缺失；自定义截面无 J 阻止空间梁计划。
- 2D 体力、3D 面牵引、节点力矩、degree/rad 和动态 scale 的量纲测试通过。
- 至少一个非正方形截面和旋转梁验证轴映射；旧 JSON 的已知物理字段可追溯，无静默丢失。

测试依据必须独立于被测实现；未运行的集成/数值验证明确列出原因，不能用 mock 或跳过测试宣称通过。

## 范围边界

不把前端渲染三角化当 FE 网格，不实现未知截面的通用扭转求解，不修改用户原始文件。

## 交付与下一模块

导入 profile 与单位/轴映射表、支持的截面 calculator、缺参数诊断及真实脱敏 fixture。

同时交付代码、必要迁移/配置/依赖、真实测试结果、例子与说明，按公共提示词更新 implementation-status 和本模块 implementation note。M00 的盘点交付、条件受限专题的真实部分交付按各自范围报告，不虚构代码完成度。

