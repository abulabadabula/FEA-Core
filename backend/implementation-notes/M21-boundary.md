# M21 — 边界member兼容分裂

此页为子阶段历史记录，当时M21整体PARTIAL；后续统一验收已完成，当前整体状态与范围见[M21总说明](M21.md)及[收口note](M21-acceptance.md)。

状态：本子阶段 **READY_FOR_REVIEW**；M21整体 **PARTIAL**，非ACCEPTED。日期：2026-10-27。

`structured-boundary/1` 对轴对齐矩形平面域生成兼容CST/Q4及边界frame/truss链。在原边界节点、member端点、截面/荷载分界处切分并共享实际FE节点，允许一根原梁跨多个连续区域边界。旧structured-rectangle/1的member拒绝语义保留。[范围、单位和映射](../docs/boundary-mesh.md)说明公共边身份、精确有理切分、质量/资源门禁和明确拒绝范围。

MeshMemberSpan与冻结MeshElementBinding记录原梁有向长度区间，校验完整连续覆盖、方向/截面/释放。结果回源原梁，保留生成子梁及恢复child身份，节点左右值分别保留；summary/envelopes同样不折叠。原节点/支座/点荷载保持，端释放仅在原外端；均布强度和坐标系保持。膜仅提供实际平移自由度，frame才激活RZ；未引入M22刚接/MPC或推断支座。

实现位于preprocessing/mesh_boundary.py和共用mesh_assembly.py；domain/mesh.py、mesh_binding.py、mesh_execution.py和plane_bundle.py接入来源区间、冻结引用及结果映射。新helper进入mesh实现pin；空扩展省略以保留历史payload/hash可读性。原revision不变，不另存生成revision；服务端和安装Worker按同一源/字节/代码pin重放，沿用鉴权与发布fence。旧pin网格需重新发布。数学内核与Pynite engine未改，M24自有3D延期。

最终证据：1117完整普通（JUnit265.195秒）+20真实PG17.11 mesh-plan专项（JUnit278.312秒），0失败/错误/跳过；51新边界测试含8个混合affine patch、18个独立Euler–Bernoulli弯曲参考（方向/释放/三种尺寸）、公共界面/跨区域梁、属性/荷载断点、预算/无效引用、hash篡改、原梁station/左右值和有符号包络。极端区域1e100 m与站点1e-300 m确认会使权重下溢；已改为定位源区域的MESH_DOMAIN_UNSUPPORTED，专门回归通过。

PG覆盖旧profile、新CST/Q4×frame/truss四场景、冻结源revision、原梁查询/包络、跨租户拒绝、较新mesh不替换输入、篡改/撤权/最终fence。run-7c931f23668543c79bf2dbf12654dd1b已正常停止/data清除，postgres0。34项过程轮在精度修复前通过，仅作历史记录；最终20项使用最终源码和安装包pin。未重跑全部数据库/独立TCP/全SDK/browser。

179应用源双目标strict mypy（win32/linux）、Ruff及331文件格式通过；157schema/44路径/192TS；70前端+5真实API示例/local构建通过。offline base31/full52非editable smoke均179源字节相同，正式包另含12迁移模块并通过无checkout迁移检查，67包lock保持。Linux目标mypy是静态检查，实际Linux隔离/目标云与G1/G2仍未验；历史Windows原生异常根因未确认，未禁用组件/隔离/限值。

[永久回执及保存的JUnit](../examples/boundary-mesh/acceptance.json)、[示例/4组实际Worker观察](../examples/boundary-mesh/README.md)绑定源码树`sha256:6cb803d9c3de9d4eef9041ea578e11f446e8fbfbc0ab51b15aad7f193147a9f0`。示例回执的整树比较曾因把打包迁移资产算入应用源码而拒绝，修正为179路径逐一比较；产品安装源没有差异。初轮26通过/辅助函数输出设置错误，后49通过；随后包络测试断言字段错误、4个PG请求page1000超过既有500上限均只修测试。失败PG数据/回执保留；精度问题修复后重新安装并跑最终完整普通及20PG，不用旧pin替代验收。

实际命令：`pytest -q --junitxml=.pytest_cache/m21-boundary-ordinary.xml`；`run_postgres_tests.py --test-path tests/integration/db/test_mesh_plans.py --timeout-seconds 900`；mypy双目标、Ruff/format、export_contracts/export_web_types、offline安装smoke、`node --test scripts/check_http_client.mjs`、前端测试和local构建；示例目录generate_evidence.py以最终PG run/pytest-222观察生成。

M21下一步为统一验收和范围收口，未跳M22。任意CAD/洞口/内部member、约束/groups/mass/functions生成等仍明确关闭。没有新依赖、迁移、阶段venv、子代理、提交、推送或部署；复用现有安装环境，uv base smoke使用隔离缓存环境。
