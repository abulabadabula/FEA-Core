# M00 基线盘点（2026-10-22）

基线：当前 checkout；已有 backend 文档为用户未提交文件，实施时保留。仓库没有后端应用、数值内核、迁移或后端测试。个人求解代码未提供；接入时需要代码位置、许可证、依赖、输入输出、单元与分析范围和独立基准。没有访问无关私人目录。

| 实际来源 | 已存在的能力 | 单位与缺口 | 责任 |
| --- | --- | --- | --- |
| `frontend/src/features/fea2d/model.ts` | v1 XY 节点、frame、三/四节点 area、UX/UY/RZ；JSON 校验 | E kN/m²，A m²，I m⁴；无求解、frame 无 ν/密度 | M02/M03/M07/M09/M20 |
| `frontend/src/features/fea2d/definitions.ts` | patterns、area sections、loads | 节点 kN/kN·m、杆 kN/m、area kN/m³；省略 definitions 不自动开启 DEAD | M03/M11 |
| `frontend/src/features/fea3d/model.ts` | v2 XYZ、frame/shell、局部端释放、Equal/Diaphragm/Body、组 | 坐标 m；rotation degrees；渲染 shell 不是 FE 网格 | M03/M07/M21/M22/M23 |
| `frontend/src/features/fea3d/projectStorage.ts` | `{model, library}` localStorage；旧 points/lines/faces 迁移 | 只传 model 缺属性库；旧几何保留为草稿 | M03/M06/M16 |
| `frontend/src/app/store/slices/propertiesSlice.ts` | 材料/截面库；默认及用户属性 | E MPa、density kg/m³、A mm²、I mm⁴、尺寸 mm；没有 J 字段 | M03/M10 |
| `frontend/src/core/section/sectionGeometry.ts` | 多形状 A/Ix/Iy 计算 | Ix=b*h³/12，Iy=h*b³/12；不是空间梁私有轴定义 | M03；M10 用弯曲/扭转基准复核 |
| `frontend/src/features/fea3d/analysisDefinitions.ts` | 静力/模态/谱/时程、质量源、函数输入校验 | function ordinate 无量纲，excitation.scale m/s²；没有动态求解 | M03/M25/M27/M28 |
| `frontend/src/features/fea/shared/combinations.ts` | Linear Add 与 Envelope 定义 | 不能将谱峰值通用线性叠加 | M11 |
| `frontend/src/pages/Projects.tsx`、`frontend/src/lib/supabase.ts` | Supabase 个人项目入口 | 未核验远端 RLS，本地前端仍耦合 Supabase | M05/M16/M17/M18 |

原前端测试位于 `frontend/tests/fea2d-model.test.mjs`、`fea3d-model.test.mjs`、`fea3d-definitions.test.mjs` 等；测试前处理行为，不是数值证据。前端 React/Three.js 工作区需要浏览器；解析 fixture 可使用 Node.js 直接运行。现有依赖见 frontend/package.json/lock；仓库未见根 LICENSE，发布前需确认项目许可证。没有已提供求解器可做基准，也没有 Pynite/FEMaster 安装与许可证验收；不得声明支持。

## P1 责任映射

| 行为 | 模块 |
| --- | --- |
| 安装、配置、CLI | M01/M17 |
| SI、schema、hash、旧 JSON 与库冻结 | M02/M03 |
| PostgreSQL、迁移、事务 | M04 |
| 身份、租户/项目/RLS | M05 |
| 项目、版本、ETag | M06 |
| 验证、DOF、编译 | M07 |
| 能力、计划、引擎选择 | M08 |
| 自有 2D / Pynite 3D 静力 | M09/M10 |
| 反力、内力、组合、质量 | M11 |
| 私有文件、完整性、下载 | M12/M15 |
| 幂等、lease、fencing、预算、恢复取消 | M13 |
| 独立 Worker、资源限制、原子发布 | M14 |
| REST、SSE、结果切片 | M15 |
| SDK、前端保存/运行/结果与版本匹配 | M16 |
| 本地无云、Windows/Linux、部署 | M17 |
| 可观测性、权限/故障/发布矩阵 | M18 |
| 引用、GC、备份与隔离恢复 | M36 |

未验证：Linux、数据库/RLS、数值分析、云部署、真实用户项目。不会因为 synthetic fixtures 可解析而视为通过这些 Gate。
