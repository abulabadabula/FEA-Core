# R19：J2金属分层厚壳的正式输入、状态与结果

日期：2026-11-01。阶段：E 二阶与非线性。初始状态：NOT_STARTED。

执行条件：主线。

前置步骤：[R06](R06-native-plane-shell-e2e.md)、[R08](R08-indexed-results-foundation.md)、[R18](R18-hinges-pushover-production.md)。必须核实实际所需子能力和证据，不能只看编号。

关联原模块：[M03](../../../backend/prompts/M03-frontend-importers-sections.md)、[M11](../../../backend/prompts/M11-postprocessing-quality.md)、[M16](../../../backend/prompts/M16-sdk-frontend-integration.md)、[M23](../../../backend/prompts/M23-shell-elements.md)、[M26](../../../backend/prompts/M26-second-order-unilateral.md)、[M35](../../../backend/prompts/M35-large-results-reports.md)。旧prompt的供应商要求按新版公共规则替换。

## 可直接执行的 Prompt

请实际完成本步骤，并先读取[公共执行规则](../00-common.md)、[总工作计划](../WORK_PLAN.md)、[执行状态](../EXECUTION_STATUS.md)和下面的代码/说明。核心FEA只用自有实现；Pynite接口保留且不执行/不作测试对照，FEMaster不接入。

- [backend/src/fea_backend/solvers/native/advanced3d/materials.py](../../../backend/src/fea_backend/solvers/native/advanced3d/materials.py)
- [backend/src/fea_backend/solvers/native/advanced3d/inelastic_model.py](../../../backend/src/fea_backend/solvers/native/advanced3d/inelastic_model.py)
- [backend/docs/native-inelastic-3d.md](../../../backend/docs/native-inelastic-3d.md)
- [backend/src/fea_backend/domain/inelastic3d.py](../../../backend/src/fea_backend/domain/inelastic3d.py)

## 本步目标

将已有平面应力J2分层MITC4厚壳接入正式服务，保留材料和厚度积分状态的物理含义。

## 后端实施

- 复用当前J2局部返回、平面应力约束和一致切线；冻结每层厚度/E/nu/屈服/H与积分设置。
- 各面内点/层/厚度点独立状态，非对称叠层保留膜弯耦合；层厚和须等于物理厚度。
- 独立结果契约保留应力/塑性应变/累积量、层/积分点位置和实际本构；质量来源不按新材料名称推断。

## 前端实施

- 提供分层厚壳编辑、总厚度校验、材料/积分参数来源和状态查看；只对已验Q4厚壳开放。
- 明确金属J2与弹性横向剪切，不提供误导性“混凝土开裂”标签；层级结果按需加载。

## 必须通过的验收

- 材料算法切线独立差分、单轴/纯剪屈服与塑性路径、ABD一阶矩/非对称耦合基准。
- 厚度/本构冲突、未支持modifier/薄壳/CST、状态试算失败及负耗散等边界拒绝。
- 实际原生Worker→分层状态查询→浏览器/SDK，输出预算和撤权正确。

## 范围与停止条件

- 不是RC分层壳，不含钢筋嵌入、开裂/压碎/损伤、界面滑移或横剪屈服。

只执行本步及必要最小依赖修复。科学理论、工程参数或环境缺项不能猜补；未验能力准确拒绝，状态保持PARTIAL/NEEDS_INPUT，不以空实现记完成。

## 日志、证据与交接

- 实施前写[开发日志](../development-log.md)，记录当前源码、依赖检查和本次子阶段；过程中记录关键决策与失败。
- 完成本步后更新[执行状态](../EXECUTION_STATUS.md)，并写本目录`implementation-notes/R19.md`；按真实交付同步后端当前能力文档，旧历史不覆盖。
- 保存本轮命令、原生测试清单/平台/结果、独立expected及误差、源码/契约/安装/回执校验和；Pynite排除项不计为通过。
- 只有本步选定范围及全部适用验收齐备才标READY_FOR_REVIEW；在回复中写明改动、证据、未运行与下一可执行步骤。
