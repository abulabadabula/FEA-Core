# M22 — 连接发现与既有 adapter 边界核验

日期：2026-10-28。范围：原模型连接检查、已有共节点运动学验证、Pynite接口盘点。
M22整体PARTIAL；本子阶段READY_FOR_REVIEW，非ACCEPTED。

1475完整普通（JUnit416.558秒）通过；196项真实PG17.11专项跨两轮覆盖：首轮30分钟超时前151项日志通过，剩余45项补跑全部通过（尾轮JUnit329.807秒），不是196项单轮全绿。70前端+5API示例/local构建通过；首次386收集/190 deselected，尾轮341 deselected，browser未收集。
成功run `run-c390a1d8b8a5409a87de0bc231314b97`已停止/data清除；源树`sha256:417950b59b26ad26e30b37dcf7242e2822653ef0a3a3306b8a1e73cb1dd07f29`。
[验收回执](../examples/connections/acceptance.json)保存真实JUnit及产物SHA。

## 实际实现

- `domain/connections.py`九个公共DTO；14个源连接profile，显式保留未知DOF和未验能力。
- `preprocessing/connections.py`按原节点ID建立附件，区分活动DOF并集/共用交集、局部释放、原支座、显式MPC参考及近重合候选。无自动合并/跨中切分/弱弹簧/补转角。
- 鉴权revision `connection-check`只读POST；原revision/hash、settings、实现pin及report hash绑定，ETag/private no-store；计算后再次鉴权。SDK校验revision/report hash，CLI提供catalog/报告和严格JSON检查。
- source报告不装配K、不选solver、不创建plan/job/artifact/result；整模型能力和数值稳定性仍由既有计划/独立计算验证。
- 9个JSON Schema、1条实际路由和9个生成TS类型增量；无需迁移、依赖或数值内核变更。
- [契约](../docs/connections.md)与[ADR0009](../docs/adr/0009-source-connections-and-adapter-boundary.md)明确M23的formulation和统一耦合前置条件。

## 独立解析依据

合成SI模型只用于验证；不是用户实际工程参数。`scripts/connection_references.py`提供输入及下列独立期望，不从待测求解器生成expected。

| 算例 | 解析量/意义 |
| --- | --- |
| frame+truss轴力 | E=1000、L=1、A分别1/2；F=300，u=300/(1000+2000)=0.1，N分别100/200 |
| frame+truss端矩 | EI=1000、L=1、M=100；UY=ML²/(2EI)=0.05、RZ=ML/EI=0.1；truss不获得转动或轴力 |
| frame+plane轴力 | CST直角三角形、厚度2、E=1000、nu=0；plane与A=1杆各轴向刚度1000；F=300，UX=0.15、杆N=150、plane sigma_x=150 |
| truss+plane轴力 | 同一解析patch，移除frame转角；UX=0.15、N=150、sigma_x=150 |
| 3D连续两段轴力 | 总长2、EA=1000、F=100；中点UX=0.1、端UX=0.2、两杆N=100，实际Pynite执行 |
| 3D连续两段弯曲 | 总长2、EI=1000、F=-100；u(x)=Fx²(3L-x)/(6EI)、theta=Fx(2L-x)/(2EI)，核对中点和自由端 |
| 重合不同ID | 两独立悬臂仅第一根加载；其端UY=-1/30，第二根为0；几何重合不传荷 |

另核对两杆连接端均释放RZ的实际机构，检查报告不宣称稳定，求解仍失败。
容差沿既有float64误差尺度：位移relative 1e-10/absolute 1e-12，杆力absolute 1e-10；安装CLI复核采用同一数量级并保留实际观测。

## 运行与证据

```powershell
.venv\Scripts\python.exe -m pytest tests/numerical/test_connections.py tests/test_connections_sdk.py -q
.venv\Scripts\python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_connections.py --timeout-seconds 600
.venv\Scripts\python.exe -m pytest -q --junitxml=.pytest_cache/m22-connections-ordinary.xml
.venv\Scripts\python.exe scripts/export_contracts.py
.venv\Scripts\python.exe scripts/export_web_types.py
.venv-m20-installed\Scripts\python.exe scripts/replay_connections.py
```

32新增普通测试通过，包含7组真实求解；十项新真实PG API测试首轮全过，run-fe6e91b9efe14899b7b50b7393363fd9已停止/data清除。196项PG用例跨两轮覆盖：首轮超时前151项日志通过，剩余45项完整补跑通过；不是196项单轮全绿。包含修改后的read-only凭据禁止创建计划断言。SDK进入真实ASGI/数据库，不冒称独立TCP或浏览器验收。

完整普通1475通过（控制台416.66秒，0失败/错误/跳过）。210源Windows/Linux目标strict mypy通过（Linux仅静态）；199schema/45实际路径/234TS；70前端、5既有HTTP示例/local构建通过，保留原chunk-size提示。

复用`.venv-m20-installed`，67包锁不变、full52包；210源与非editable安装逐字节匹配，迁移HEAD0011、实际Native/Pynite、Windows隔离子进程/私有文件通过。offline base31包也能检查连接，不要求可选SDK/Pynite。7安装CLI求解、5拒绝边界保存在`examples/connections`；不声明本轮新增Worker发布。

PyniteFEA3.2.0的FEModel3D源码SHA与selected API signatures记录在[pinned源码盘点](../examples/connections/pynite-source-inventory.json)。专用MPC方法名称搜索为空仅是源码盘点观察，不能推论所有等效实现不可能；本平台adapter仍拒绝外部MPC和未验surface，绝不重复施加约束。

最终回执生成器`scripts/finalize_connections.py`读取真实JUnit/PG回执和四份API观测，检查成功库已停止/data清除，比较上一Body生产solver/checker/postprocessor与adapter源码pin，核对Pynite engine字节不变，再保存source hash与产物SHA。

## 开发中修正与剩余边界

首轮新数值fixture误将节点/工况ID、壳单元/截面ID重复；原全局ID检查正确拒绝。只修正合成输入命名，未放宽验证、物理期望或误差阈值。CLI局部变量重名及family字符串类型推断在strict mypy中发现并修正。最终普通全过。

M22整体保持PARTIAL，二维Equal/XY diaphragm/Body及本次既有共节点范围分别可审阅。空间MPC、plane/shell/solid MPC、混用或重叠组、未验组合/包络保持关闭。M23下一步仅评估明确板壳formulation并形成ADR；实际壳DOF/荷载/恢复和梁壳耦合另验，不能因Pynite存在plate/quad API自动放行。自有3D/M24按用户要求延期。

本轮未运行完整数据库套件、旧独立TCP/完整SDK/browser验收、Linux实际隔离或目标云/S3；G1/G2及平台既有PARTIAL边界保持。不创建新阶段venv，不提交/推送/部署。

首轮run-5863a98d1af241ee8993a472d36272b7达到1800秒runner时限，exit124；数据库已停止、data/日志保留。未产生完整JUnit，不将该轮记为通过。按精确已通过node ID排除151项，仅补跑其余45项；最终回执校验两组ID无交集且并集196，保留两轮证据。未修改数值容差、Worker时间/内存限制或测试断言。

运行期间外部新增src/selfcode个人代码。未修改、导入、打包或验收该目录；本轮Ruff范围为src/fea_backend、tests、scripts，strict mypy范围为src/fea_backend（210源）。广义src检查会包含该未接入目录，不计为本轮通过范围。自有3D/M24仍延期。
