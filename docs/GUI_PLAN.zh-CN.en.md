# 统一 GUI 规划 / Unified GUI Plan

版本 / Version: 1.3  
日期 / Date: 2026-10-21  
范围 / Scope: Start screen · PDF Plan · 2D FEA · 3D FEA

本文件整理对话中确认的 GUI 规则，并与当前前端核对。它是后续开发与验收基准，不表示所有规划已经实现。本次交付仅新增文档。

This document consolidates the GUI decisions confirmed in this conversation and checks them against the current frontend. It is a development and acceptance baseline, not a claim that every target feature exists. This delivery adds documentation only.

状态 / Status:

- **A — 已确认 / Agreed**：对话中明确要求或已接受的规则。
- **P — 建议补齐 / Proposed**：为完整方案补充，需确认后再开发。
- **G — 当前差异 / Current gap**：实现与目标之间的已知差异。

目录 / Contents:

- [中文版](#中文版)
- [English version](#english-version)
- [实现对应关系 / Implementation references](#实现对应关系--implementation-references)

---

# 中文版

## 1. 模块定位与总体原则

**A** 三种模块使用相同的布局、视觉语言、树视图和属性编辑原则，通过模块标志提供不同能力，避免分别维护三套 GUI。

| 模块 | 定位与对象 | 不应混入的内容 |
| --- | --- | --- |
| PDF Plan | 在图纸平面上标注和建立建筑构件；PDF 页面、Plan Sheet、Storey、Column、Beam、Wall、Slab、Portal Frame、Measure | 不直接套用 FEA 的纯节点连接规则 |
| 2D FEA | 典型二维结构力学建模；XY 节点、Frame、二维连续体 Area、节点约束、荷载 | Portal Frame、Wall、PDF 楼层和裁图流程 |
| 3D FEA | 空间有限元前处理；XYZ 节点、空间 Frame、Shell、约束、端释放、荷载 | PDF 裁图；未经实现的求解与结果功能 |

**A** 职责固定：左侧输入和显示实体属性；右侧列出对象和材料/截面库；Canvas 负责定位、选择和绘制。Canvas/树选择后的实体信息始终显示在左侧。

**A** 不恢复已移除的 Layer 功能。楼层统一使用 **Storey**，代码名称按职责命名，避免 `story` / `storey` 歧义。后续清理不得误删返回入口、TreeView、状态栏和选择联动。

## 2. 截面布局与视觉规范

```text
┌────────────────────────────────────────────────────────────────┐
│ ← Back to Start │ 模块 │ File Edit View Draw Define Assign Tools│
├────────────────────────────────────────────────────────────────┤
│ 工具条：模块专用；FEA 固定八个操作                               │
├────────────────┬───────────────────────────┬───────────────────┤
│ Left panel     │ Canvas                    │ Right panel       │
│ 命令输入       │ 图纸 / 二维模型 / 三维模型│ PDF: Storey       │
│ 实体属性       │ 选择、高亮、预览、绘制    │ Structure         │
│ 单一连续滚动区 │                           │ Properties        │
├────────────────┴───────────────────────────┴───────────────────┤
│ Status bar：命令、选择、坐标/单位、视图、保存/错误状态           │
└────────────────────────────────────────────────────────────────┘
```

**A** 菜单栏在最上方，其下是工具条；状态栏固定底部；左右面板可调宽、收起和展开，Canvas 使用剩余空间。

**A** FEA 的 **Back to Start** 是顶部常驻可见按钮，同时保留 File 菜单入口，不计入八个工具条操作。

**A** 左侧内容按自然高度连续滚动，不限制为 55% 高度，不给空工作流保留下半部空间。删除 `Draw · Preprocessor` 等无操作意义的标题和重复说明。

**A** 属性窗口采用原 3D 的纵向表单样式：第一行实体标签，字段标签在输入框上方；统一字体、背景、边框、间距和选中状态。

**P** 尺寸参考：菜单栏 48 px、工具条 44 px、状态栏 32 px；左侧初始宽度 260–280 px、右侧 280–300 px。窄屏可滚动工具条，但不能挤掉返回入口。

## 3. 初始页与模块切换

| 状态 | 显示 | 隐藏 |
| --- | --- | --- |
| 尚未打开 PDF 的初始页 | 应用标识、PDF 上传/拖入入口、2D FEA/3D FEA 入口 | 模块菜单、绘图工具条、右侧模块面板 |
| PDF 已打开 | PDF 菜单、专用工具、页面导航、Canvas、对应右侧 tabs、状态栏 | FEA 专用分类和命令 |
| 2D/3D FEA | 对应菜单、八操作工具条、左右面板、Canvas、状态栏 | PDF 工具和 Storey tab |

**A** 进入模块时显示对应右侧面板，之后允许用户收起。选择对象时自动打开已收起的左侧。返回不是 Clear Model，正常切换不丢弃已提交模型。

**A** 通过独立 PDF 工作区可见状态区分初始页和已加载图纸。PDF 与 FEA 的 Back to Start 都显示初始页，保留图纸；初始页通过 Resume PDF 恢复图纸。初始页 2D/3D 按钮使用蓝色 hover/focus 反馈。

## 4. 菜单栏

**A** FEA 顺序固定为 **File / Edit / View / Draw / Define / Assign / Tools**，均使用下拉菜单。通过能力配置显示差异；未实现命令隐藏，暂不适用的已实现命令禁用。

| 菜单 | 下拉内容 | 模块差异 |
| --- | --- | --- |
| File | New Model；Import JSON；Export JSON；Back to Start | 替换/清空模型需明确确认 |
| Edit | Undo；Redo；Move；Multiple；Split Frame；Combine Frame；Delete Selected；Clear Selection；Clear Model | 无历史或无兼容选择时禁用相应操作 |
| View | Fit View；Reset View；Grid；Object Labels；Assignment Symbols；Left Panel；Right Panel | 3D 增加 Standard Views → ISO / XY / XZ / YZ |
| Draw | Node；Frame；Area Element / Shell | 2D 为 Area；3D 为 Shell；不包含 Wall/Portal Frame |
| Define | Materials；Section Properties → Frame Sections、Area/Shell Sections | 定义库通过管理对话框维护 |
| Define | Load Patterns；Load Cases；Load Combinations；Mass Sources；Functions → Response Spectrum、Time History | 不遗漏 Case、Combination、Function；仅显示实际支持类别 |
| Define | Joint Constraints；Groups | 当前主要用于 3D，2D 不支持项隐藏 |
| Assign → Joint | Restraints；Constraints | 2D UX/UY/RZ；3D 六自由度；命名约束按能力提供 |
| Assign → Frame | Sections；End Releases | 2D 无相同端释放数据时不暴露该命令 |
| Assign → Area/Shell | Sections | 保留连续体/壳模型差异 |
| Assign → Groups | 分组分配 | 仅支持模块显示 |
| Assign → Loads | Joint Loads；Frame Loads → Uniform Distributed Loads；Area Body Forces / Shell Uniform Loads | 按目标维度、分量和真实单位显示 |
| Tools | Check Model；Snap to Grid；Coordinate Units → m / cm / mm | 单位/吸附设置在菜单；不暴露未实现的 3D 网格吸附 |

**A** Draw 只列几何工具，不放 Finish Drawing、Cancel Drawing；结束与取消由鼠标和键盘控制。菜单不能是可点击但无实际行为的占位项。

**P** PDF 可逐步采用同样顶层菜单语言，把现有 Material/Section/Load 组织到 Define/Assign，但列项依据 PDF 能力替换。**G** 当前 PDF 尚未完全采用这套共用下拉体系。

## 5. 工具条

**A** FEA 固定八项，顺序为：

1. Select。
2. Undo。
3. Redo。
4. Check Model。
5. Hide / Show Left Panel。
6. Hide / Show Right Panel。
7. Import JSON。
8. Export JSON。

绘图、定义、分配和单位设置进入菜单；按钮有图标、文字、禁用和当前状态。返回按钮位于顶部菜单栏。

PDF 保留 Select、Column、Beam、Wall、Slab、Rect Slab、Portal Frame、Measure、Crop Plan 与实际支持的吸附类型，保留现有快捷键和 tooltip；不把这些建筑构件工具带入 FEA。

**P** PDF 颜色/线宽等浮动快捷操作可保留，完整实体属性仍以左侧为目标位置。

## 6. Left panel：命令输入与实体属性

| 状态 | 显示内容与规则 |
| --- | --- |
| Select、无选择 | 简短空状态或空白，无长说明、空的固定高度容器 |
| Select、单选 | 统一实体属性窗口，第一行是实体标签 |
| Select、多选 | 数量和类型摘要、兼容的批量 Assign；不以某一实体属性代表全部选择 |
| Draw Node | 2D 输入 XY、3D 输入 XYZ，配 Add Node；新增后继续输入，不自动显示新节点属性 |
| Draw Frame/Area/Shell | 必要命令参数和适用实体信息；3D 支持输入已有节点 ID，2D 保留现有画布流程 |
| Define | 对应定义管理对话框/入口，不与实体属性混淆 |
| Assign | 针对打开命令时的已有选择显示目标摘要、兼容字段、Apply to Selection；后续 Canvas/树选择退出 Assign，显示实体属性 |
| Edit 几何命令 | 已选对象数量、偏移/复制份数/等分段数、Apply/Cancel；重新选择对象退出命令并显示属性，详见 11.5 |
| Check | 问题、严重程度、定位入口；不声称完成结构求解 |

**A** Draw Node 中显式选择已有对象，退出坐标输入并显示属性。单纯创建节点不等于选择该节点。

**A** 单位、Grid、Snap 等一般设置不放在左侧；整个面板只有一个连续滚动区域。移除标题不留下空的下半部工作区。


**A — 选择优先于 Assign**：Canvas 或 Structure 树中显式选择对象、双击或 Inspect 时，退出当前 Assign 输入，切换到实体属性模式。单选显示该实体属性，多选显示选择摘要；自动展开左侧，保持右侧当前 tab，不自动应用尚未提交的 Assign 参数，也不因选择操作修改模型。

Assign 采用“先选择目标，再打开命令”的流程。若打开命令时无选择/选择不兼容，显示说明并禁用提交；选择新对象后先显示属性，需要分配时再次打开 Assign。分配后仍可继续查看该命令的反馈，但下一次实体选择必须恢复属性窗口。

| 前处理事件 | 左侧结果 | 模型行为 |
| --- | --- | --- |
| 已有选择 → 打开 Assign | 对应分配输入和目标摘要 | 不修改模型 |
| Assign 输入中 → Canvas/树选择实体 | 退出 Assign，显示新选择的属性/多选摘要 | 不自动分配，不提交草稿 |
| Assign 输入中 → Inspect/双击 | 恢复当前对象属性 | 不修改模型 |
| 当前选择 → 重新打开 Assign → Apply to Selection | 分配反馈 | 校验后显式提交 |
| Frame/Area/Shell 命令中选节点 | 维持该绘图命令与节点序列 | 按已有绘图提交规则处理 |

以上区分“用户显式检查选择”和“绘图内部的选点/提交回调”，不能为了退出 Assign 而中断连续画线、面边界收集或命令记忆。

**P** 2D 是否提供与 3D 相同的手输节点序列，需要后续确认。

## 7. Right panel：树与定义库

| 模块 | Tabs | 树分类/内容 |
| --- | --- | --- |
| PDF | Storey、Structure、Properties | Plan Sheets/楼层；建筑构件；材料与截面库 |
| 2D FEA | Structure、Properties | Nodes、Frame Members、Area Elements、Restraints、Load Assignments；材料、Frame/Area 截面 |
| 3D FEA | Structure、Properties | Nodes、Frame Members、Shells、Restraints、Constraints、Groups、Load Patterns、Load Assignments；材料、Frame/Shell 截面 |

**A** 共用 TreeView：展开/收起、分类计数、实体标签、摘要、搜索、Expand All/Collapse All、多选、选中高亮。

**A** 右侧 **Properties 只显示材料和截面定义信息**，不是节点、构件或荷载的实体编辑器；库项可以打开库管理对话框。

**A** Canvas 与树选择同步。单击、双击、Inspect 都把实体信息送到左侧，不强行切换右侧 Properties tab；左侧收起时自动展开。

**P** 后续可增加 Load Cases、Load Combinations、Mass Sources、Functions 树分支。菜单已有管理入口，不代表树分支已实现。

## 8. 属性窗口的顺序与字段

```text
Entity label：Node N1 / Frame F1 / Area A1 / Shell S1
  Geometry
  Constraints
  Material
  Section
  Loads
Apply Properties
```

**A** 不适用分组省略，适用但未赋值的分组显示 Unassigned/None assigned。字段先修改草稿，Apply Properties 校验后一次提交、保存并进入撤销历史；草稿中的荷载移除也随 Apply 提交。

| 分组 | Node | Frame | Area/Shell |
| --- | --- | --- | --- |
| 标签 | 类型、稳定 ID | F1 | A1/S1 |
| Geometry | 可编辑 XY/XYZ | 端节点、端点坐标、长度；3D 局部轴转角 | 有序边界节点和坐标；2D Plane Stress/Plane Strain |
| Constraints | 2D UX/UY/RZ；3D UX/UY/UZ/RX/RY/RZ；关联命名约束 | 3D I/J 端释放，局部 U1/U2/U3/R1/R2/R3；2D 端节点支承摘要 | 边界节点约束摘要，不虚构直接面约束 |
| Material | 通常省略 | 材料、E；3D 通过截面关联 | 材料、E、泊松比；3D 通过 Shell 截面关联 |
| Section | 通常省略 | 截面库、A、惯性矩，保留面内/空间参数差异 | 厚度、截面库、连续体/壳行为 |
| Loads | 模式、力和力矩 | 模式、均布荷载 | 模式、体力/面均布荷载 |

**A** 对地支承、构件端释放、命名节点约束是不同概念；必须区分全局/局部轴。荷载编辑显示真实目标、模式、分量和单位。

**A** 2D E/A/I 是元素本身的数值，从库选取属于复制参数；3D 通过截面 ID 引用定义及材料。不能为了样式一致伪造相同的引用机制。

**P** 切换对象时未提交草稿的“保留/放弃”提示可后续补齐；当前不能声称已有保护，不应把切换选择当作自动提交。

## 9. Canvas 对象显示与设置

| 对象/状态 | 表达方式 |
| --- | --- |
| PDF | 保留原图；Plan Sheet 是裁剪/对齐引用，不破坏 PDF |
| Node | 清晰标记、可开关 N 标签；区分选中与候选状态 |
| Frame | 2D/3D 共用蓝色实线、橙色选中态、线宽基准 3；F 标签和截面/未分配信息保留 |
| Area/Shell | 半透明填充、清晰边界、A/S 标签；2D Area 与 3D Shell 共用默认浅灰透明（25%）、选中浅绿色（60%）与对应边界颜色 |
| 支承 | 绿色符号；2D 滑移为三角形加双滚轮；3D 平面滑移为朝受限方向的支座与滚轮，六自由度全约束为嵌固块/剖线，铰支和部分约束保持区别 |
| 命名约束 | 紫色连接示意，靠线型/图例与普通构件区别 |
| 荷载 | 红色全局轴分量箭头；各非零分量显示正负数值和真实单位；节点力矩用轴向弧形箭头，标签按荷载分组并以引线连接 |
| 选中 | 橙色或共用强调色，与树选择同步 |
| 候选节点 | 橙色环/亮点，高亮与点击采用同一候选判定 |
| 预览 | 橙色虚线橡皮筋；面含活动边、闭合边和浅填充；不写入模型 |

**A** View 提供 Grid、Object Labels、Assignment Symbols、Fit/Reset，3D 提供标准视图。显隐只改变视图，不删除对象或分配。

**A** 荷载不再显示为单根合力向量。2D 显示 FX/FY 和节点 MZ，3D 显示 FX/FY/FZ 和节点 MX/MY/MZ。零分量隐藏；箭头长度为示意，不按分量数值同比缩放，大小以数值标签为准。线/面荷载当前在单元中心标示荷载强度，单位区分 kN、kN·m、kN/m、kN/m²、kN/m³，不把强度误写成总合力。Object Labels 控制数值标签，Assignment Symbols 控制荷载符号和标签；显隐不改模型。3D 标签跟随投影，优先避免相互重叠。

**A** 节点候选拾取与网格吸附独立。关闭 Grid Snap 仍须只连接已有节点。候选范围按屏幕像素计算，当前阈值 12 CSS px，缩放不改变操作范围。

**A** 鼠标离开 Canvas 或结束命令时清除候选/活动鼠标预览；已选边界可保留到命令结束。预览覆盖层不拦截拾取。

**G** 当前 2D 节点偏深色、3D 偏蓝；Frame 已统一蓝色，命名约束仍为紫色。**P** 后续统一默认色表并用线型、图例消除冲突，避免仅靠颜色。

**P** 后续统一扩展分类显隐、标签密度、线宽、透明度和独立荷载模式过滤。3D 投影节点重叠时的深度优先/候选切换也属于待补齐项，不宣称已实现。

## 10. 单位与 Status bar

**A** Tools → Coordinate Units 提供 m/cm/mm，改变显示不改变实际尺寸、拓扑或物理参数；坐标输入换算后存储。FEA 几何统一存为 m，常用力为 kN。

**A** 材料库 E 为 MPa、截面库常用 mm，交换到 kN/m²、m²、m⁴ 时显式换算。E/A/I、荷载等保持实际标注的单位，不能只改标签。PDF 的 pt、图纸比例尺和工程坐标不可混为 FEA 设置。

**P** 完整力/质量/面积/惯性矩/密度/荷载单位系统需要另行评审；当前坐标菜单不等于全量物理单位转换。

| Status bar 信息 | PDF | 2D FEA | 3D FEA |
| --- | --- | --- | --- |
| 基本状态 | 页码/总数、图纸 | 当前工具、选择数 | 工具/工作流、选择数、本地保存/错误 |
| 坐标参考 | 比例尺、工程原点 | Plane XY、原点 | Global XYZ、Z up、视图方向 |
| 鼠标坐标 | PDF X/Y（pt）、ENG X/Y | 当前单位 X/Y | **P** 当前工作平面/捕捉节点 XYZ，注明参考 |
| 操作反馈 | 标定/原点/绘图提示 | 阶段与错误摘要 | 阶段、检查/保存错误摘要 |
| 视图操作 | 缩放、Fit Width/Page、Fullscreen | 缩放、Fit Width/View、Fullscreen | ISO/XY/XZ/YZ、Fit View、Fullscreen；缩放读数为 **P** |

**A** 状态简短，错误优先于一般提示；坐标不可用显示 `—`，完整属性不塞进状态栏。

**G** 2D 已有鼠标坐标，3D 暂无动态 XYZ。屏幕点并不唯一对应三维坐标，必须先确定工作平面/捕捉参考，不能虚构 Z。

**P** 后续统一状态栏组件与阶段提示，包括“右键结束 / 空闲右键重复上次绘制”；当前部分提示文字还需与 Node/Frame/Area 实际行为对齐。

## 11. 命令与鼠标 Events

### 11.1 状态模型

**A** 共用状态概念：Idle/Select、Draw Node、Draw Frame、Draw Area/Shell、Define、Assign、Check。临时状态为候选节点、鼠标位置、节点序列、预览、上一次绘图工具。

**A** 绘制命令中只有 Draw Node 创建 FEA 节点。Frame/Area/Shell 连接的 ID 必须已存在；空白点击不创建节点，不清空待绘序列。明确执行 Edit → Multiple / Split Frame 时可按参数创建节点。悬停、预览、菜单打开、单位切换不产生模型修改或撤销记录。

### 11.2 FEA 事件矩阵

| 事件 | Select | Draw Node | Draw Frame | Draw Area/Shell |
| --- | --- | --- | --- | --- |
| 左键已有节点 | 单选/修饰键多选，左侧显示属性 | 退出输入并选择该节点 | 设起点；已有起点则提交一个单元 | 追加边界；至少 3 点后重复首点可闭合 |
| 左键空白 | 无修饰键时清除选择 | 2D 可建点；3D 当前使用 XYZ + Add Node | 忽略 | 忽略 |
| 鼠标移动 | 选择反馈 | 适用定位反馈 | 节点高亮、起点到鼠标/候选的预览线 | 节点高亮、已有边界、活动边、闭合边预览 |
| 右键单击 | 有历史则重复本模块上次 Draw，否则不操作 | 结束 Draw Node | 结束连续绘制，保留已完成单元 | 放弃未完成边界，不提交面 |
| 再次右键 | 空序列重启记住的工具 | 同左 | 重新选择任意起点 | 重新开始边界 |
| Enter（Canvas/树） | 不提交绘图 | 不定义隐式建点提交 | 不额外提交 Frame | 合法则闭合、提交、退出；无效/不足则提示并保留命令 |
| Esc（非表单） | 不误提交 | 取消 | 清除未完成起点并退出 | 清除未完成边界并退出 |

**A** 提交 AB 后以 B 继续绘制 BC；右键结束后再次右键，不能沿用旧端点，必须重新选起点。上次命令记忆保存工具，不保存未完成节点序列。

**A** 闭合不重复保存首节点。2D 为有效 3 节点三角形/4 节点凸四边形；3D Shell 至少 3 个有序、共面、不自交节点。验证失败不提交。

**A** 3D 任意屏幕点击不猜测 XYZ，当前建点使用左侧输入。**P** 如增加点击建点，必须先提供可见工作平面与深度规则。

### 11.3 视图导航与事件优先级

| 手势 | PDF/2D | 3D |
| --- | --- | --- |
| 平移 | 中键拖动、Space + 左键拖动 | 右键拖动 |
| 旋转 | 无空间旋转 | 左键拖动 Orbit，与单击区分 |
| 缩放 | 当前 Ctrl + 滚轮；状态栏缩放 | 滚轮 |
| 右键单击/拖动 | 拖动后不触发重复 | 右键拖动不结束/重复命令 |

**A** 优先尊重输入框/菜单/对话框焦点，再处理视图导航，再处理拾取/绘图。输入控件中的 Enter/Esc 不冒泡为 Canvas 绘图提交。

**A** 单击/拖动采用小距离阈值；Canvas/树可获得键盘焦点。绘图 Enter 在树行激活之前捕获，防止重复选点。Frame/Area/Shell 只拾取节点，不因点中线/面而丢失序列。

### 11.4 典型流程

1. Node：Draw → Node → XY/XYZ → Add Node → 继续输入；显式选择已有节点后看属性。
2. Frame：Draw → Frame → A → 预览 → B 提交 AB → C 提交 BC → 右键结束 → 再右键 → D 开始新段。
3. Area/Shell：顺序选已有节点 → 检查预览 → Enter 闭合退出；右键放弃未提交边界。
4. 属性：Canvas/树选择 → 左侧编辑草稿 → Apply → 校验、保存、Undo 历史。
5. Define/Assign：建立材料/截面/荷载定义 → 选兼容对象 → Assign → 参数 → Apply to Selection。
6. 荷载：选择实体 → 左侧 Loads 查看全部已分配项 → 修改/移除 → Apply Properties。
7. Check：查看几何/分配问题 → 定位并修正；通过不代表结构稳定或求解成功。
8. 返回：Back to Start → 离开模块，不清空模型；重入恢复已提交数据。

### 11.5 几何编辑：Move / Multiple / Split Frame / Combine Frame

**A** 2D/3D 共用 Edit 命令与左侧参数窗口。先在 Canvas/树中选择对象，再打开命令；不兼容的命令禁用。左侧显示命令名称、选择数量、参数、Apply 和 Cancel，不占用右侧定义库。重新选择对象立即退出编辑并恢复其属性；Cancel 或 Esc 放弃参数，输入框中的 Esc 也可取消。

| 命令 | 参数与行为 |
| --- | --- |
| Move | 节点、Frame、Area/Shell 可选；输入 ΔX、ΔY，3D 另有 ΔZ，遵循菜单坐标单位。选中单元的节点一起移动，共享节点只移动一次；连接它们的其他单元也随之改变。 |
| Multiple | 按同样偏移追加 1–100 份，位置为原位置加 i×偏移；保留单元材料、截面等属性，重合位置复用节点。默认不复制荷载与节点约束，可勾选 Copy loads and node restraints；不复制分组和命名约束。已有节点上的不兼容分配拒绝提交，不覆盖。 |
| Split Frame | 仅选 Frame；输入 2–100 个等分段。保留原材料/截面，每段保留原均布荷载强度；保留原构件两端释放，新增内部端不设释放。新内部节点自由，重合时复用已有节点；分组扩展至所有子段。 |
| Combine Frame | 至少选择两个连续共线且兼容的 Frame，无额外参数。保留外端释放及荷载强度；不累加均布荷载。拒绝分叉、断链、属性或荷载不一致、内部释放，以及删除中间节点会丢失支承、节点荷载、其他连接或显式引用的情形；分组必须覆盖整条链或完全不覆盖。 |

**A** Apply 先对完整结果进行几何/引用校验，再一次提交并保存一条 Undo 记录；失败显示原因，不修改模型，Redo 可重做。拒绝重合节点、重复或退化单元、3D 非共面 Shell 及违反 Diaphragm 高程的结果。编辑不改变工具条八操作，也不允许 Frame/Area/Shell 绘制在空白处自动建点。

## 12. PDF 专用流程与边界

**A** 保留 PDF 构件、Plan Sheet、Storey、比例尺、原点语义；统一样式不能删除 PDF 的 Column/Wall/Portal，也不能将它们加入 2D FEA。

流程：打开 PDF → 页面 → 标定比例尺/原点 → 必要时 Crop Plan → 基准图纸/共享原点/对齐 → Storeys → 绘制构件 → 定义/分配材料、截面和荷载 → 查看属性与树。

**G** PDF 工具有独立结束规则，例如 Slab 的 Enter/双击、Beam/Wall/Portal 的右键结束。FEA 的“只连接已有节点”和“空闲右键重复”不能假定已用于 PDF。

**P** 将重复命令、统一属性或完整菜单推广至 PDF 时，需逐工具适配验收，保留标定、裁图和现有快捷键。

## 13. 数据与实现约束

**A** 面板折叠/恢复不能重放旧的绘图事件：每个绘图提交/取消事件只消费一次，旧 Assign 命令不能在恢复属性时重新接管左侧或打开对话框。

**A** 复用 Shell、菜单配置、TreeView、属性分组和绘图事件；通过模块适配器提供数据与命令。共享展示不强制统一 2D/3D 模型格式。

**A** 导入、提交和定义删除校验 ID、几何、引用、有限值、兼容性；删除节点处理相连单元/荷载，不留孤立引用；新增定义兼容旧纯几何项目。

**A** JSON 保存已提交且实际支持的模型/定义，不保存临时预览。新建/清空明确确认；本地保存失败可见，不能无条件声称 Saved locally。

**P** 上次命令默认在当前模块会话内记忆，不承诺跨刷新或跨模块共享；面板宽度保留现有本地记忆。未提交草稿切换保护需另行补齐。

## 14. 后续项与验收

**G/P** 需要后续处理的事项：PDF 菜单/属性/事件适配；3D 动态 XYZ 和明确工作平面；完整物理单位系统；全部分析定义树分支；高级显示过滤；重叠节点拾取；2D 手输序列；草稿保留/放弃提示。当前聚焦前处理，不承诺求解器和结果功能。

验收清单：

- 初始页隐藏模块工具条和右侧面板，进入模块显示匹配界面。
- 两种 FEA 常驻返回按钮、八操作工具条、下拉菜单均保留；Draw 无 Finish/Cancel。
- 2D 无 Wall/Portal，PDF 保留对应工具；不恢复 Layer。
- Canvas/树选择同步，左侧显示实体，右侧 Properties 只放材料/截面。
- 属性顺序一致，适用字段可编辑、Apply 校验提交并支持撤销。
- Draw Node 只显示输入，建点不自动弹属性，显式选择旧节点显示属性。
- 单位在菜单，换算不改变真实模型；3D 无 55% 限制和空下半部。
- Frame/Area/Shell 只连已有节点，高亮与拾取一致，移动有预览且不写模型。
- 连续 Frame、右键结束/重复、拖动不误触发；Enter 合法闭合、右键放弃边界。
- Assign 打开后再选实体，立即恢复左侧属性；重新打开 Assign 后可正常显式分配，选点不修改模型。
- Move/Multiple/Split/Combine 在两种 FEA 中共用参数窗口，遵循坐标单位，一次提交对应一次 Undo；校验失败不修改模型，拆分/合并保留荷载强度和适用端释放。
- 表单焦点不触发 Canvas 快捷键；保存错误、旧文件、导入导出、Undo/Redo、分配和检查有回归验证。

---

# English version

## 1. Module purpose and principles

**A** All modules share layout, visual language, TreeView and inspection rules. Use a module flag and capability adapters instead of maintaining three unrelated GUIs.

| Module | Purpose and objects | Exclusions |
| --- | --- | --- |
| PDF Plan | Plan-based annotation/building modeling; PDF pages, Plan Sheets, Storeys, columns, beams, walls, slabs, portal frames, measurement | Do not impose FEA-only existing-node connectivity rules |
| 2D FEA | Conventional planar structural mechanics; XY nodes, frames, continuum areas, restraints and loads | Portal Frame, Wall, PDF storey/cropping workflows |
| 3D FEA | Spatial finite-element preprocessing; XYZ nodes, frames, shells, constraints, releases and loads | PDF cropping; unimplemented analysis/results |

**A** Left = input and entity properties; right = organization and material/section libraries; canvas = positioning, picking and drawing. Canvas/tree entity selection always updates the left panel.

**A** Do not restore Layer. Use **Storey** consistently and avoid ambiguous `story`/`storey` implementation names. Cleanup must preserve navigation, TreeView, status bars and selection synchronization.

## 2. Layout and visual system

```text
┌────────────────────────────────────────────────────────────────┐
│ ← Back to Start │ Module │File Edit View Draw Define Assign Tools│
├────────────────────────────────────────────────────────────────┤
│ Module toolbar: exactly eight FEA actions                       │
├────────────────┬───────────────────────────┬───────────────────┤
│ Left panel     │ Canvas                    │ Right panel       │
│ Command input  │ PDF / planar / spatial    │ PDF: Storey       │
│ Entity fields  │ Selection, hover, preview,│ Structure         │
│ One scroll area│ drawing                   │ Properties        │
├────────────────┴───────────────────────────┴───────────────────┤
│ Status: command, selection, coordinates/units, view, save/errors│
└────────────────────────────────────────────────────────────────┘
```

**A** Menu above toolbar, fixed status bar below, resizable/collapsible side panels and remaining space for canvas.

**A** A permanently visible **Back to Start** header button supplements the File entry and does not count toward the eight toolbar actions.

**A** One natural-flow left-panel scroll area: no 55% cap, empty reserved lower workflow pane, `Draw · Preprocessor` heading or repeated introductory text.

**A** Follow the original 3D vertical form style: entity label first, labels above inputs, consistent typography, backgrounds, borders, spacing and selection states.

**P** Reference sizes: 48 px menu, 44 px toolbar, 32 px status; initial left width 260–280 px and right width 280–300 px. Narrow layouts may scroll toolbars without hiding navigation.

## 3. Start screen and module navigation

| State | Show | Hide |
| --- | --- | --- |
| Start without PDF | Identity, PDF upload/drop target, 2D/3D FEA entries | Module menus, drawing toolbar, module right panel |
| PDF loaded | PDF tools/menus, page navigation, canvas, matching tabs, status | FEA-specific categories/commands |
| 2D/3D FEA | Matching menus, eight actions, panels, canvas, status | PDF tools and Storey tab |

**A** Open the matching right panel on module entry; allow subsequent collapse. Entity selection opens the left panel if collapsed. Back is not Clear Model; normal navigation preserves committed models.

**A** A separate PDF visibility state distinguishes the launcher from a loaded document. PDF and FEA Back to Start show the launcher while retaining the PDF; Resume PDF restores it. The initial 2D/3D buttons use blue hover/focus feedback.

## 4. Menus

**A** FEA order is **File / Edit / View / Draw / Define / Assign / Tools**, with capability-driven dropdowns. Hide unimplemented commands; disable implemented commands that are temporarily incompatible.

| Menu | Entries | Differences |
| --- | --- | --- |
| File | New Model; Import JSON; Export JSON; Back to Start | Confirm replacement/clearing |
| Edit | Undo; Redo; Move; Multiple; Split Frame; Combine Frame; Delete Selected; Clear Selection; Clear Model | Disable without relevant history/compatible selection |
| View | Fit View; Reset View; Grid; Object Labels; Assignment Symbols; Left Panel; Right Panel | 3D adds Standard Views → ISO/XY/XZ/YZ |
| Draw | Node; Frame; Area Element / Shell | Area for 2D, Shell for 3D; no Wall/Portal |
| Define | Materials; Section Properties → Frame and Area/Shell Sections | Definition-management dialogs |
| Define | Load Patterns; Load Cases; Load Combinations; Mass Sources; Functions → Response Spectrum and Time History | Do not omit cases, combinations or functions; expose supported categories only |
| Define | Joint Constraints; Groups | Primarily 3D; hide unsupported 2D entries |
| Assign → Joint | Restraints; Constraints | 2D UX/UY/RZ versus 3D six DOFs; named constraints where supported |
| Assign → Frame | Sections; End Releases | Do not expose releases without supporting 2D model data |
| Assign → Area/Shell | Sections | Preserve continuum/shell distinctions |
| Assign → Groups | Group assignments | Supported modules only |
| Assign → Loads | Joint Loads; Frame Loads → Uniform Distributed Loads; Area Body Forces / Shell Uniform Loads | Match actual targets, components and units |
| Tools | Check Model; Snap to Grid; Coordinate Units → m/cm/mm | General settings in menus; no unsupported 3D snapping |

**A** Draw contains geometry tools only, with no Finish Drawing/Cancel Drawing. Completion/cancellation belongs to input events. No clickable empty placeholders.

**P** PDF may adopt this top-level vocabulary, moving existing Material/Section/Load actions into Define/Assign with PDF-specific capabilities. **G** Its current dropdown system is not fully unified.

## 5. Toolbars

**A** Exactly eight FEA actions, in order:

1. Select.
2. Undo.
3. Redo.
4. Check Model.
5. Hide/Show Left Panel.
6. Hide/Show Right Panel.
7. Import JSON.
8. Export JSON.

Drawing, definitions, assignments and units belong in menus. Provide icons, labels, disabled/active feedback. Back to Start stays in the header.

PDF retains Select, Column, Beam, Wall, Slab, Rect Slab, Portal Frame, Measure, Crop Plan and supported snapping, shortcuts and tooltips. Do not move these building tools into FEA.

**P** Lightweight PDF color/stroke shortcuts may remain; full entity information targets the left inspector.

## 6. Left panel

| State | Content and rules |
| --- | --- |
| Select, none | Brief empty state/empty content; no long instructions or empty fixed-height containers |
| Select, one | Unified inspector, entity label first |
| Select, multiple | Count/type summary and compatible batch Assign; never represent all objects with one entity's fields |
| Draw Node | XY in 2D, XYZ in 3D, Add Node; continue entry without auto-inspecting the new node |
| Draw Frame/Area/Shell | Necessary command fields and applicable entity information; typed existing-node IDs in 3D, existing canvas workflow in 2D |
| Define | Relevant management dialogs/access, separate from entity inspection |
| Assign | Target the selection present when opening the command; show compatible fields and Apply to Selection. A later canvas/tree pick exits Assign and opens entity inspection |
| Geometry Edit | Selected target count, offset/copy count/segment count and Apply/Cancel; a new pick restores inspection. See 11.5 |
| Check | Issues, severity and location actions; not a structural solver |

**A** Explicit existing-object selection during Draw Node leaves entry and inspects that object. Creation alone is not selection.

**A** Units, Grid and Snap stay in menus. Use one continuous scroll area without an empty reserved lower pane.


**A — Selection takes precedence over Assign:** explicit canvas/Structure-tree picks, double-clicks and Inspect exit Assign inputs and restore entity inspection. Single selection shows entity properties; multiselection shows a summary. Open the left panel, retain the current right tab, and never auto-apply uncommitted assignment values or modify the model merely because selection changed.

Assignments follow **select targets first, then open Assign**. If targets are missing/incompatible, explain and disable submission. Picking new targets restores inspection; reopen Assign explicitly to allocate properties. Assignment feedback may remain after Apply, but the next entity pick must restore the inspector.

| Preprocessing event | Left-panel result | Model behavior |
| --- | --- | --- |
| Existing selection → open Assign | Assignment inputs and target summary | No model edit |
| Assign → canvas/tree entity pick | Exit Assign; show new entity or multiselection summary | No automatic assignment or draft commit |
| Assign → Inspect/double-click | Restore current entity properties | No model edit |
| Current selection → reopen Assign → Apply to Selection | Assignment feedback | Explicit validated commit |
| Node picks during Frame/Area/Shell | Retain drawing command and pending connectivity | Existing drawing-commit rules |

Distinguish explicit inspection from internal drawing picks/commit callbacks. Exiting Assign must not break continuous frames, area-boundary collection or last-command memory.

**P** Equivalent typed node-sequence entry for 2D requires confirmation.

## 7. Right panel

| Module | Tabs | Categories/content |
| --- | --- | --- |
| PDF | Storey, Structure, Properties | Plan Sheets/storeys; building components; material/section libraries |
| 2D FEA | Structure, Properties | Nodes, Frame Members, Area Elements, Restraints, Load Assignments; material and Frame/Area sections |
| 3D FEA | Structure, Properties | Nodes, Frame Members, Shells, Restraints, Constraints, Groups, Load Patterns, Load Assignments; material and Frame/Shell sections |

**A** Shared TreeView: expand/collapse, counts, labels, summaries, search, Expand All/Collapse All, multiselection and highlights.

**A** Right **Properties contains material/section definitions only**, never selected node/member/load editors. Library items may open management dialogs.

**A** Canvas/tree selection synchronizes. Click, double-click and Inspect target the left panel without forcing the right Properties tab; open the left panel if needed.

**P** Add Load Cases, Load Combinations, Mass Sources and Functions branches later if needed. Existing dialogs do not imply tree coverage.

## 8. Entity inspector

```text
Entity label: Node N1 / Frame F1 / Area A1 / Shell S1
  Geometry
  Constraints
  Material
  Section
  Loads
Apply Properties
```

**A** Omit inapplicable groups; show Unassigned/None assigned where applicable. Edit a draft, then validate/save once through Apply Properties and add undo history. Draft load removals commit with Apply.

| Group | Node | Frame | Area/Shell |
| --- | --- | --- | --- |
| Label | Type and stable ID | F1 | A1/S1 |
| Geometry | Editable XY/XYZ | End IDs/coordinates, length; 3D local-axis rotation | Ordered boundary IDs/coordinates; 2D Plane Stress/Plane Strain |
| Constraints | 2D UX/UY/RZ; 3D UX/UY/UZ/RX/RY/RZ; named constraints | 3D I/J releases in local U1/U2/U3/R1/R2/R3; 2D support summary | Boundary restraint summary, no invented face restraints |
| Material | Normally omitted | Material/E, referenced through section in 3D | Material/E/Poisson ratio, referenced through shell section in 3D |
| Section | Normally omitted | Library, A, inertias; retain planar/spatial distinctions | Thickness, library, continuum/shell behavior |
| Loads | Pattern, forces, moments | Pattern and distributed loads | Pattern and body/surface loads |

**A** Ground restraints, end releases and named inter-node constraints are different concepts. Identify global/local axes. Load editing identifies actual target, pattern, components and units.

**A** 2D E/A/I are element values copied from libraries; 3D references sections/materials by ID. Shared styling must not pretend these data relationships are identical.

**P** Add keep/discard protection for dirty drafts later. Do not claim it exists or treat selection changes as implicit commits.

## 9. Canvas rendering and settings

| Object/state | Representation |
| --- | --- |
| PDF | Preserve originals; Plan Sheets are crop/alignment references |
| Node | Clear marker, switchable N label, distinct selected/candidate states |
| Frame | Shared 2D/3D solid blue line, orange selection and width baseline 3; retain F labels and section/unassigned information |
| Area/Shell | Translucent fill, clear edges, A/S label; 2D areas and 3D shells share faint grey at 25% opacity when idle, pale green at 60% when selected, and matching edge colors |
| Support | Green symbols; 2D rollers use a triangle and two wheels. 3D planar slides orient to the restrained normal; six-DOF fixity uses a block/hatching; pins and partial restraints remain distinct |
| Named constraint | Purple connections, distinguished by line style/legend |
| Load | Separate red global-axis component arrows, signed values and actual units; nodal moments use axis-normal arcs; grouped labels link to load locations |
| Selection | Orange/shared accent synchronized with tree selection |
| Candidate | Orange halo/dot; same rule for highlight and actual picking |
| Preview | Orange dashed rubber band, active/closing edges and light fill; never stored in model |

**A** View provides Grid, Object Labels, Assignment Symbols, Fit/Reset and 3D standard views. Visibility never deletes objects/assignments.

**A** Loads use components rather than a single resultant. 2D shows FX/FY and nodal MZ; 3D shows FX/FY/FZ and nodal MX/MY/MZ. Hide zero components. Arrow lengths are schematic; read magnitudes from labels. Member/surface loads currently indicate intensity at the element center, preserving kN, kN·m, kN/m, kN/m² and kN/m³ distinctions rather than reporting a total resultant. Object Labels controls values; Assignment Symbols controls glyphs and values. Visibility never changes data. 3D value groups track projection and prefer non-overlapping positions.

**A** Node picking is independent of grid snapping. Disabling grid snap never permits free node generation by Frame/Area/Shell. Use screen-pixel distances; current candidate radius is 12 CSS px and remains stable with zoom.

**A** Clear candidate/active pointer preview on leave or command exit; selected boundary edges may remain until command completion. Overlays must not intercept picking.

**G** Current 2D nodes are darker and 3D bluer; frames now share blue styling while named constraints remain purple. **P** Harmonize colors and distinguish semantics through line styles/legends, not color alone.

**P** Future display settings: category visibility, label density, widths, opacity, load-pattern filtering and depth-priority/cycling for overlapping projected nodes. Do not claim all are implemented.

## 10. Units and status bars

**A** Tools → Coordinate Units offers m/cm/mm. Display changes preserve dimensions, topology and parameters; convert inputs into canonical metres. Current common force unit is kN.

**A** Material E uses MPa and section geometry commonly uses mm. Explicitly convert to kN/m², m² and m⁴. E/A/I and loads retain their labeled units; never change labels without values. PDF pt/scale/engineering coordinates remain distinct.

**P** A complete force/mass/area/inertia/density/load unit system needs separate review; coordinate-unit selection alone is not that system.

| Status information | PDF | 2D FEA | 3D FEA |
| --- | --- | --- | --- |
| Basic | Page/total, sheet | Tool, selection count | Tool/workflow, count, local-save/error status |
| Reference | Scale, engineering origin | Plane XY, origin | Global XYZ, Z up, view direction |
| Pointer | PDF X/Y in pt, engineering X/Y | X/Y in current units | **P** Working-plane/snapped-node XYZ with reference identified |
| Feedback | Calibration/origin/drawing | Stage/error summary | Stage/check/save errors |
| View | Zoom, Fit Width/Page, Fullscreen | Zoom, Fit Width/View, Fullscreen | ISO/XY/XZ/YZ, Fit View, Fullscreen; zoom readout is **P** |

**A** Compact messages; errors outrank ordinary hints; unavailable coordinates use `—`. Full properties belong on the left.

**G** 2D has live coordinates; 3D lacks live XYZ. An arbitrary screen point has no unique 3D position: define a working plane/snap reference before displaying XYZ.

**P** Unify status components and stage hints, including right-click end/repeat. Current wording still needs alignment with actual Node/Frame/Area behavior.

## 11. Commands and mouse events

### 11.1 State model

**A** Shared concepts: Idle/Select, Draw Node, Draw Frame, Draw Area/Shell, Define, Assign, Check. Temporary state: candidate, pointer, sequence, preview, last drawing tool.

**A** Among Draw commands, only Draw Node creates FEA nodes. Frame/Area/Shell connectivity IDs must exist. Blank clicks neither create nodes nor discard pending sequences. Explicit Edit → Multiple / Split Frame may create nodes from parameters. Hover, preview, menus and unit changes create no model edits/undo records.

### 11.2 FEA event matrix

| Event | Select | Draw Node | Draw Frame | Draw Area/Shell |
| --- | --- | --- | --- | --- |
| Left-click node | Select/modifier multiselect; inspect left | Leave entry and inspect | Set start or commit one frame | Append; clicking first after ≥3 nodes may close |
| Left-click blank | Clear without modifier | 2D may create; 3D uses XYZ + Add Node | Ignore | Ignore |
| Move | Selection feedback | Applicable positioning | Candidate highlight, start-to-pointer/candidate preview | Candidate, existing boundary, active edge and closure preview |
| Stationary right-click | Repeat module's last Draw if any | End | End chain, retain committed members | Discard unfinished boundary without creating face |
| Next right-click | Restart remembered tool with empty sequence | Same | Choose any new start | New boundary |
| Enter in canvas/tree | No drawing commit | No implicit creation commit | No extra frame | Valid: close/commit/exit; invalid/insufficient: feedback and stay active |
| Esc outside forms | No accidental commit | Cancel | Clear pending start and exit | Clear pending boundary and exit |

**A** AB retains B for BC. End/repeat resets the start; remember the tool, not unfinished connectivity.

**A** Do not duplicate the first node in stored connectivity. 2D supports valid triangles/convex quads; 3D shells need ≥3 ordered, coplanar, non-self-intersecting nodes. Invalid geometry never commits.

**A** Current 3D creation does not guess XYZ from screen clicks. **P** Future click creation requires an explicit visible working plane/depth rule.

### 11.3 Navigation and precedence

| Gesture | PDF/2D | 3D |
| --- | --- | --- |
| Pan | Middle-drag; Space + left-drag | Right-drag |
| Rotate | No spatial orbit | Left-drag Orbit, distinguished from click |
| Zoom | Current Ctrl + wheel; status controls | Wheel |
| Right-click vs drag | Drag must not repeat | Right-drag must not end/repeat |

**A** Respect form/menu/dialog focus, then navigation, then picking/drawing. Enter/Esc in controls must not trigger canvas commits.

**A** Use a small movement threshold for click/drag. Canvas/tree are focusable; capture drawing Enter before tree-row activation. Frame/Area/Shell pick nodes only; clicking lines/surfaces must not discard the sequence.

### 11.4 Typical workflows

1. Node: Draw → Node → XY/XYZ → Add Node → continue; explicitly select an existing node to inspect.
2. Frame: A → preview → B commits AB → C commits BC → right-click ends → right-click repeats → D starts fresh.
3. Area/Shell: ordered existing nodes → inspect preview → Enter commits/exits; right-click discards unfinished boundary.
4. Properties: canvas/tree selection → left draft → Apply → validation/save/undo history.
5. Define/Assign: create material/section/load definitions → compatible selection → Assign → parameters → Apply to Selection.
6. Loads: select entity → inspect all assigned loads → edit/remove → Apply Properties.
7. Check: locate/correct geometry/assignment issues; passing is not proof of stability or solved analysis.
8. Return: visible Back to Start → leave without clearing; re-enter restores committed data.

### 11.5 Geometry editing: Move / Multiple / Split Frame / Combine Frame

**A** Both FEA modules share Edit commands and a left parameter panel. Select targets in the canvas/tree first; incompatible commands are disabled. The left panel shows the command, selection count, inputs, Apply and Cancel. Picking a new entity exits editing and restores its inspector. Cancel or Escape discards inputs, including Escape inside an input field. The right library remains unchanged.

| Command | Parameters and behavior |
| --- | --- |
| Move | Select nodes, Frames or Areas/Shells; enter ΔX, ΔY and, in 3D, ΔZ in the menu-selected coordinate unit. Move element nodes together and each shared node once; other connected elements follow those nodes. |
| Multiple | Create 1–100 additional copies at i×offset. Retain element material/section properties and reuse coincident nodes. Copy loads and node restraints is optional and off by default; groups and named constraints are not duplicated. Reject conflicting assignments on reused nodes instead of overwriting them. |
| Split Frame | Frames only; enter 2–100 equal segments. Retain material/section and the original uniform load intensity on each segment. Preserve original outer end releases; new internal ends have no releases. New interior nodes are free; reuse existing coincident nodes. Expand frame group membership to every segment. |
| Combine Frame | Select at least two compatible Frames forming one continuous collinear chain. No extra parameters. Preserve outer releases and load intensity without summing uniform loads. Reject branches, disconnected chains, differing properties/loads, internal releases, or loss of intermediate supports, nodal loads, other attachments or explicit references. Each group must contain the entire chain or none of it. |

**A** Apply validates the complete geometry/references before one atomic commit and one Undo entry; Redo restores it. Errors explain the failure and leave the model unchanged. Reject coincident nodes, duplicate/degenerate elements, nonplanar 3D Shells and invalid Diaphragm elevations. Keep the eight-action toolbar and existing-node-only Frame/Area/Shell drawing rules.

## 12. PDF-specific workflows

**A** Preserve PDF component, Plan Sheet, Storey, scale and origin semantics. Unification must neither delete PDF Column/Wall/Portal nor add them to 2D FEA.

Workflow: Open PDF → page → calibrate scale/origin → optional Crop Plan → base/shared origin/alignment → Storeys → components → define/assign materials, sections and loads → properties/tree.

**G** PDF tools have individual completion rules, e.g. Slab Enter/double-click and Beam/Wall/Portal right-click termination. Do not assume FEA existing-node rules or idle-right-click repetition already covers PDF.

**P** Extending repetition, unified properties or complete menus to PDF requires per-tool adaptation/acceptance while preserving calibration, cropping and shortcuts.

## 13. Data and implementation constraints

**A** Collapsing/restoring a panel must not replay old drawing events. Consume each drawing commit/cancel event once; stale Assign commands must not regain control or open dialogs when restoring inspection.

**A** Reuse shell, menus, TreeView, property groups and event rules with module adapters. Shared presentation does not force identical 2D/3D model schemas.

**A** Validate IDs, geometry, references, finite values and compatibility on import/commit/definition removal. Node deletion handles connected elements/loads without orphan references; new definitions retain legacy geometry-only compatibility.

**A** JSON stores supported committed data, not previews. Confirm replacement/clearing; surface save failures instead of an unconditional saved message.

**P** Last-tool memory defaults to the current module session, without promising reload persistence/cross-module sharing. Retain existing panel-width persistence; dirty-draft protection needs separate work.

## 14. Follow-up and acceptance

**G/P** Follow-up items: PDF menus/properties/events, 3D live XYZ/working planes, complete units, full analysis-definition tree coverage, advanced display filters, overlapping-node picking, 2D typed sequences and dirty-draft prompts. Scope is preprocessing, not a solver/results commitment.

Acceptance checklist:

- Start hides module toolbar/right panel; entry shows matching UI.
- Both FEA modules retain visible Back to Start, eight actions and dropdowns; no Finish/Cancel in Draw.
- 2D excludes Wall/Portal; PDF retains them; Layer stays removed.
- Canvas/tree synchronize; entity details go left; right Properties contains libraries only.
- Ordered applicable fields validate/commit through Apply and support Undo.
- Draw Node is entry-only; creation does not auto-inspect; explicit selection does.
- Units are menu settings and preserve physical geometry; no 55% cap/empty lower pane.
- Frame/Area/Shell connect existing nodes; hover/picking agree; live preview never mutates data.
- Frames chain; right-click ends/repeats from fresh start; dragging never repeats accidentally.
- Enter closes valid faces; right-click cancels unfinished boundaries; invalid geometry does not commit.
- Picking an entity after Assign restores inspection without model edits; reopening Assign still applies explicitly.
- Move/Multiple/Split/Combine share left inputs across both FEA modules, respect coordinate units and commit one Undo step; invalid edits are atomic and split/combine preserve load intensity and applicable outer releases.
- Forms do not invoke canvas shortcuts; regress save errors, legacy files, import/export, Undo/Redo, assignments and checks.

---

# 实现对应关系 / Implementation references

修订 / Revision 2026-11-05 — 分析诊断 / Analysis diagnostics：

- 保存/分析失败时，先显示阻断错误；诊断保留 error/warning/info 严重程度，并在数量截断前优先保留错误。缺少截面 J 时指出需要 mm⁴ 数值和来源，指导在右侧 Properties 的截面库编辑定义；不猜测 J，不更改几何或荷载。
- 未分配目录截面的保留通知默认折叠，汇总数量并明确它们不阻止保存/分析；展开后仍可查看完整字段路径。
- Show blocking errors first and retain error/warning/info severity, prioritizing errors before diagnostic count limits. Missing section J explains the required mm⁴ value/provenance and points to the section library editor; never guess J or mutate geometry/loads.
- Collapse repetitive unused-library notices by default, show their count and nonblocking meaning, and retain full paths in the expanded list.

路径相对项目根目录；它们描述当前实现位置，不代表增加产品能力。  
Paths are relative to the project root; they identify current implementation areas, not additional product capabilities.

| 职责 / Responsibility | 文件 / Files |
| --- | --- |
| GUI 约束 / Conventions | `frontend/AGENTS.md` |
| 外壳与切换 / Shell/navigation | `frontend/src/components/editor/EditorShell.tsx`, `EditorWorkspace.tsx` |
| FEA 顶部栏与菜单 / Chrome/menus | `frontend/src/features/fea/shared/FEAChrome.tsx`, `menuConfig.ts` |
| 共用属性 / Shared properties | `frontend/src/features/fea/shared/EntityProperties.tsx` |
| 几何编辑 / Geometry editing | `frontend/src/features/fea/shared/geometryEditing.ts`, `GeometryEditPanel.tsx` |
| 2D | `frontend/src/features/fea2d/TwoWorkspace.tsx`, `TwoObjectInspector.tsx` |
| 3D | `frontend/src/features/fea3d/ThreeWorkspace.tsx`, `ObjectInspector.tsx`, `PreprocessorPanel.tsx`, `ThreeViewport.tsx` |
| 绘图规则与记忆 / Drawing/memory | `frontend/src/features/fea/shared/drawingEvents.ts`, `useDrawingKeys.ts`, `useDrawingCommandMemory.ts` |
| 高亮/预览 / Feedback | `frontend/src/features/fea/shared/drawingFeedback.ts`, `DrawingOverlay.tsx` |
| 右侧与树 / Right/tree | `frontend/src/components/editor/InspectorPanel.tsx`, `frontend/src/components/structure/StructureTree.tsx` |
| PDF 顶部栏 / PDF chrome | `frontend/src/components/editor/AppHeader.tsx`, `EditorToolbar.tsx` |
| PDF/2D 状态栏 / Status | `frontend/src/components/editor/EditorStatusBar.tsx` |
| UI 单位状态 / Unit setting | `frontend/src/app/store/slices/uiSlice.ts` |

维护原则：保留 A 规则；P 项确认后开发；完成 G 项后同步文档与验收。  
Maintenance: preserve A rules, confirm P before implementation, and update documentation/acceptance when closing G items.

修订 / Revision 2026-10-21：2D 网格捕捉使用独立开关、0.5 m 网格和可见目标预览；坐标输入、Frame/Area 规则不变。 / 2D grid snapping uses its own toggle, a 0.5 m grid and visible targets; explicit coordinate entry and existing-node Frame/Area rules remain unchanged.

修订 / Revision 1.1：明确前处理中的“先选对象，再 Assign；后续选择恢复属性”状态切换，覆盖 Canvas、树、多选和 Inspect；保留绘图内部选点。 / Defined preprocessing selection/Assign transitions for canvas, tree, multiselection and Inspect while preserving internal drawing picks.

修订 / Revision：3D Frame 与 2D 共用蓝色/橙色样式；3D 使用可见宽线渲染。平面滑移预设 Slide XY/XZ/YZ 分别只约束 UZ/UY/UX，释放平面内平移；Fixed 约束全部六自由度。符号只表达真实约束，不改模型自由度。 / 3D frames share 2D blue/orange styling and use visible thick-line rendering. Slide XY/XZ/YZ restrain only UZ/UY/UX respectively; Fixed restrains all six DOFs. Symbols reflect restraints without changing model DOFs.

修订 / Revision：用户确认“竖直的显示”指“数值显示”；2D/3D 均分解为坐标轴荷载分量并显示带符号数值及单位。 / The user clarified that the request means numeric values: both modules display signed axis components and units.
