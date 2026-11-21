# Synthetic frontend fixtures

所有 JSON 为按照当前 TypeScript 字段构造的 synthetic 数据，不是用户真实项目。生成脚本：`backend/scripts/create_source_fixtures.py`。独立校验使用原前端 `parseModel2D` / `parseProject`：`node --experimental-strip-types backend/scripts/validate_frontend_fixtures.mjs`（仓库根目录，需前端依赖）。

| 文件 | 目的 |
| --- | --- |
| fea2d-geometry.json | 无定义/荷载的几何草稿 |
| fea2d-frame.json | frame、支座、节点力矩、工况、组合、质量源与动态函数 |
| fea2d-area.json | frame/area 混合与体力密度 |
| fea3d-frame.json | `{model,library}`、圆截面、90°、局部 RZ 释放 |
| fea3d-frame-missing-j.json | 非正方形矩形，原前端合法但缺 J |
| fea3d-missing-library.json | 原前端合法，后端须诊断属性缺失 |
| fea3d-shell.json | shell 及面牵引，不宣称有分析网格 |
| fea3d-legacy.json | 原 points/lines/faces，不自动增加 selfWeight |
| invalid-reference.json | 错误节点引用，原前端必须拒绝 |

2D E kN/m²，A m²、I m⁴；3D E MPa，截面 mm/mm²/mm⁴、density kg/m³。坐标 m、荷载 kN 系列、rotation degrees。动态 scale 后续以 m/s² 输入，不额外乘 g。fixture 中未给空间重力向量；不能默认变成实际工程条件。
