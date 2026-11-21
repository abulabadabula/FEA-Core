# R06：纯Area、板壳与梁壳静力前后端接入

日期：2026-11-01。阶段：B 静力闭环。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R04](R04-contracts-capabilities-errors.md)、[R05](R05-native-frame-static-e2e.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M20](../../../backend/prompts/M20-plane-continuum-elements.md)、[M23](../../../backend/prompts/M23-shell-elements.md)、[M07](../../../backend/prompts/M07-validation-compilation.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/docs/native-planar-surfaces.md](../../../backend/docs/native-planar-surfaces.md)
- [backend/docs/native-surface-behaviors.md](../../../backend/docs/native-surface-behaviors.md)
- [backend/src/fea_backend/solvers/native/shell](../../../backend/src/fea_backend/solvers/native/shell)
- [backend/src/fea_backend/solvers/native/plane_adapter.py](../../../backend/src/fea_backend/solvers/native/plane_adapter.py)
- [frontend/src/features/fea2d](../../../frontend/src/features/fea2d)
- [frontend/src/features/fea3d](../../../frontend/src/features/fea3d)

## 本步目标

接通现有二维plane和三维四类面行为，保证输入语义、有效DOF、荷载和输出各自正确。

## 后端实施

- 按CST/Q4 plane stress/strain、Membrane、Plate-Thin、Shell-Thin、Shell-Thick分别匹配现有真实规则。
- 保持Cartesian平面、矩形Adini/一般凸Q4 MITC4、匹配边与有限积分点限制，不按节点数推断同一种壳。
- 区分2D体力N/m³、3D牵引/压力N/m²、自重与法向；只返回实际膜力/弯矩/剪力/上下表面应力与availability。

## 前端实施

- 输入面behavior、厚度、材料和面荷载/坐标系，展示法向和物理单位；按模型能力发送输出字段。
- 结果表按实体、积分点、局部轴/上下表面浏览，保留null；已有3D视图不因渲染正常而显示计算通过。

## 必须通过的验收

- plane/membrane patch、板弯曲/厚度缩放/网格收敛，法向反转与压力合力合矩独立核对。
- 纯Area、纯膜/薄板/薄壳/厚壳及已验梁壳混合，真实原生Worker和浏览器各有代表闭环。
- 非法法向荷载、翘曲/倾斜/悬挂节点/不支持组合明确拒绝；无虚假钻转或零填充。

## 范围与停止条件

- 只接通已验证的显式匹配网格；新几何范围在R10/X01另验，不能为通过UI修改单元理论。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R06.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
