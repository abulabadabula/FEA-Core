# X03：有标定依据的自有RC材料与截面子集

日期：2026-11-01。阶段：X 条件专题。初始状态：NOT_SELECTED。

执行条件：条件扩展：确认RC目标、材料模型及合法标定数据后执行。

前置步骤：[R18](R18-hinges-pushover-production.md)、[R19](R19-layered-metal-shell-production.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M23](../../../backend/prompts/M23-shell-elements.md)、[M24](../../../backend/prompts/M24-native-3d-timoshenko.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)、[M32](../../../backend/prompts/M32-design-check-plugins.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)
- [backend/src/fea_backend/solvers/native/advanced3d/materials.py](../../../backend/src/fea_backend/solvers/native/advanced3d/materials.py)
- [backend/prompts/M32-design-check-plugins.md](../../../backend/prompts/M32-design-check-plugins.md)

## 本步目标

依据明确工程用途和可用试验/文献数据，先实现一种RC材料/截面路线，独立于现有金属J2。

## 后端实施

- 先确认混凝土/钢筋模型、单位、单调或循环范围、约束/配筋/标定与验证资料；选择纤维梁截面或分层壳中的一个首期子集。
- 自有实现本构/一致切线/试算提交/截面或厚度积分，记录开裂/压碎/损伤等实际采用机制及未覆盖机制。
- 本构参数和设计规范参数分开，结果可追溯到材料状态与数据来源，按实际范围注册能力。

## 前端实施

- 材料曲线/参数来源、配筋或层/纤维定义、适用范围/缺项及状态结果输入输出。
- 不把J2金属壳换标签称RC；没有标定参数不生成真实项目默认值。

## 必须通过的验收

- 材料独立应力—应变/切线、卸载/循环如被支持、截面解析或公开基准与网格/积分敏感性。
- 参数变化/退化/不收敛诊断、状态回滚与能量适用检查。
- 原生任务/浏览器的受限RC算例及R28设计参数来源隔离。

## 范围与停止条件

- 材料本构开发不以R28规范验算为前置；若输出设计合格结论或供规范约束优化使用，另需R28中相应规则通过。
- 缺工程/标定资料只完成评估与缺项，不开放正式RC能力。
- 剪切退化、粘结滑移、循环捏拢、塑性长度、几何耦合不能作为未验证的默认附带功能。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/X03.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
