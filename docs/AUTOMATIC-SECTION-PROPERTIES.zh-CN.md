# 截面定义时自动补齐三维分析参数

用户选择截面形状并输入尺寸后，定义窗口直接预览 A、Ix、Iy、J 和可计算的 Ay/Az。保存时附带公式来源和 `section-geometry/1` 版本，不需要逐项填写来源。截面库默认值、新建、复制、编辑、项目 JSON 导入和旧项目重新打开均接入同一计算逻辑。

已有人工或型录输入不会被自动值覆盖。改变形状或尺寸会清除旧的覆盖参数并重新计算；修改名称不会清除覆盖值。可以在“Manual / catalog overrides and calculation sources”中恢复自动值。圆形的有效剪切面积还会随所属材料的泊松比更新，人工提供的有效面积保留。

## 计算范围

长度使用 mm，面积 mm²，惯性矩和扭转常数 mm⁴。库中的 Ix、Iy 分别映射到三维求解器的 Iy、Iz。J 是 Saint-Venant 扭转常数，不能普遍用 Ix + Iy 代替。

| 形状 | 自动 J | 自动有效剪切面积 |
| --- | --- | --- |
| 实心矩形 | 设 a 为长边、b 为短边，J = ab³/3 × [1 − 0.63(b/a)(1 − (b/a)⁴/12)]，弹性近似 | 两向均为 5A/6，近似 |
| 实心圆 | πd⁴/32，精确几何公式 | 两向均为 6A/[7 + ν²/(1+ν)²]，使用所属材料 ν |
| 同心圆管 | π(D⁴−di⁴)/32，精确几何公式 | 薄壁近似 A/2 |
| 方管 | 薄壁闭口中线公式 t(B−t)³，理想直角 | 两向均为 5/6 × 2(B−t)t，近似 |
| 对称 H/I 型 | 薄壁开口条带求和 [2b tf³ + (h−2tf)tw³]/3 | Ay 取双翼缘面积的 5/6，Az 取翼缘中心间腹板面积的 5/6；近似，方向与求解器映射一致 |
| PFC 槽钢 | 同一开口条带求和公式，忽略圆角 | 不自动推测两向有效面积；默认 Euler–Bernoulli 梁不需要它们 |
| L 角钢 | 薄壁中线条带求和 (a+b−t)t³/3 | 不自动推测。原几何轴存在耦合，仍保留三维主轴检查 |
| Custom | 不推测。A、Ix、Iy 无法唯一决定 J | 不推测 |

薄壁算法设置实现保护条件：各相关厚度/条带宽度不大于 0.2。方管采用中线边长，H 型采用翼缘全宽和净腹板高度，槽钢采用翼缘外伸宽度和净腹板高度，角钢采用中线腿长；圆管剪切面积使用厚度/外半径。这个阈值是本实现限制，不是规范给定的误差保证。超过条件时保留空值并提示使用经验证的参数，不把薄壁公式当作任意厚壁截面的解。

上述空心和开口公式适用于理想均质、等厚、无圆角截面；不包含轧制圆角、翘曲约束和剪心偏移。剪切面积为已含修正系数的有效面积，后端不会再乘一次系数。Timoshenko 若缺少任一有效面积，仍须提供经验证的输入；PFC 不使用 H 型弱轴剪切面积冒充。

角钢的 J 自动补齐不代表完成了主轴转换。当前后端继续拒绝直接使用 L 型几何轴惯性矩进行解耦三维梁分析，需要具备正确方向的 Custom 主轴定义。此改动不会静默旋转构件或修改原来的二维惯性矩。

公式依据：[Oasys 矩形扭转](https://docs.oasys-software.com/structural/gsa/references-theory/rectangular-sections/)、[其他截面扭转](https://docs.oasys-software.com/structural/gsa/references-theory/other-sections/)、[实心截面剪切面积](https://docs.oasys-software.com/structural/gsa/references-theory/solid-sections/)、[薄壁截面剪切面积](https://docs.oasys-software.com/structural/gsa/references-theory/thin-walled-sections/)。

## 项目兼容与费用

旧项目只补充缺失的分析参数，不更改已有几何、荷载、截面分配、A/Ix/Iy 或人工来源。JSON 往返和撤销/恢复均携带这些参数。云端已冻结的 revision 不会被修改，使用补齐参数需要重新保存 revision。

计算完全在浏览器本地完成，不新增后台轮询、API 请求、数据库结构、云求解或付费服务。GitHub Actions、Git 自动部署及免费预算保持现状；推送和手动部署须单独取得用户授权，并在本地发布记录中保存管理面核验结果。

## 本地验证

- `cd frontend` 后执行 `npm run test:native` 和 `npm run build`。
- `node --experimental-strip-types tests/section-import.local.mjs`：直接调用本地 Python 导入器，验证自动参数、mm→SI 换算、来源版本、EB/Timoshenko 和角钢主轴保护；不启动服务器或连接数据库。
- 显式运行 `node tests/section-properties.browser.mjs`（通过 `FEA_BROWSER_MODULE` / `FEA_BROWSER_EXECUTABLE` 指定已有本地 Playwright/Chrome）：仅连接本机 Vite，阻断外部请求，覆盖新建、尺寸编辑、人工来源验证、恢复自动值和旧库补齐。

任何后续推送、部署或线上配置修改仍须先审阅 [免费层操作规范](FREE-TIER-OPERATIONS.zh-CN.md)，并运行该操作对应的 preflight。本次验证不访问线上服务。

2026-11-24 本地验证结果：265 项前端测试通过，TypeScript/Vite 构建通过，11 组三维 EB/Timoshenko 参数导入检查通过；截面定义浏览器回归和共享 2D/3D 工作区浏览器回归均通过，未产生外部请求。

同次前端发布还将工具按钮、Preprocessing、Postprocessing 和 Load pattern 合并到共享单行工具栏，统一其英文标签、状态和提示；窄屏使用紧凑按钮与横向滚动。该布局在本地 2D/3D 工作区回归中验证，另通过 14 组分析/结果界面回归和 5 项共享菜单测试。

用户人工验收：刷新页面后检查两种工作区仅有一条工具栏，荷载选择与前后处理切换正常；定义标准截面只填写形状/尺寸，确认 J 等预览和保存自动完成；旧模型重新打开后保存新的 revision，使用自己的模型验证结果。不要让发布脚本自动执行这些线上操作。
