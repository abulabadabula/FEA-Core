# M21 — 矩形区域生成与生成节点来源子阶段

此页为子阶段历史记录，当时M21整体PARTIAL；后续统一验收已完成，当前整体状态与范围见[M21总说明](M21.md)及[收口note](M21-acceptance.md)。

本页保留对应子阶段的历史源码pin与验收记录。2026-10-27后续边界分裂已实施，当前进度见[M21边界子阶段](M21-boundary.md)。

状态：本子阶段 **READY_FOR_REVIEW**；M21整体 **PARTIAL**，非ACCEPTED。

本页保留生成子阶段历史验收；后续冻结网格计划已实施，最新进度见[M21绑定子阶段](M21-binding.md)。

M20保持READY_FOR_REVIEW。M21显式网格及structured-rectangle/1矩形生成子阶段均READY_FOR_REVIEW，M21整体PARTIAL；1041完整普通（JUnit226.592秒）+54真实PG17.11专项（JUnit457.994秒）单轮全过，0失败/错误/跳过。PG收集284、230明确deselected，2browser未收集；覆盖生成6、显式网格8、M12文件、M07预处理、纯plane生产及既有全部Worker，不代表全数据库/TCP/SDK/browser重跑。174源Windows/Linux目标strict mypy、153schema/44路径/188TS、base31/full52复用非editable安装、6组安装mesh/solve/check CLI、70前端+5实际API示例/local构建通过。源revision不变，生成节点独立，点支座不扩展为整边约束；生成canonical在测试中明确另存revision，不冒称plan已消费mesh artifact。成功测试库已停止/data清除，失败回执/data保持。下一仍为M21冻结plan mesh引用及边界member兼容分裂；洞口/任意CAD未启用，不跳M22。M20数值/M11共享后处理及Pynite hash保持，3D继续PyniteFEA3.2.0，自有3D/M24延期，G1/G2=false，既有未验边界保持。

最终成功run `.pg-test/run-00a33ff1ba194fd88ad7400355bad9f3`：54通过/230deselected/0失败错误跳过，console458.08秒，exit0/未超时/stopped=true/data removed；成功6项run为`.pg-test/run-92625ad5c34241608a3a2f54f55d3958`（JUnit84.143秒），两者均无native异常。最终postgres进程0。源树`sha256:5140cfc60f7c7f52012004f5c414662854a440a5ed030a6655978e939190cdd6`；174安装源与工作区逐字节相同，67包锁未改。

[永久回执](../examples/generated-mesh/acceptance.json)包含1041普通、86网格针对（43新生成）、54真实PG（6新生成）、4组真实发布/独立revision/Worker/结果回源、6安装mesh-check/plane-solve/plane-check、base/full、双目标strict mypy/Ruff、70前端/5API示例/local构建及hash。首次Windows原生访问异常未在后续整轮复现；根因仍未确认，不能声称平台问题已修复。失败运行与不完整JUnit边界明确保留。

API示例首次glob仅匹配0项并被回执计数门禁拒绝。改用`node --test scripts/check_http_client.mjs`后实际5项通过；初始空日志checksum为`sha256:2fcb425ec0a673d2be6119e6f466c859ba37f1df4a0447926a4d0b89073e12a2`，未将0项计为成功。

## 实施与诊断过程记录（下列待验描述为当时进度）

新增structured-rectangle/1，复用现有MeshRequest/AnalysisMesh、M07/M21显式门禁与私有input发布，不新增依赖、迁移、环境或并行服务。支持轴对齐矩形及全边匹配的拼接/凹形拼接，生成Q4或CST；目标尺寸限制所有单元边长。共享边按源节点ID和有理分段比例复用，不按坐标自动连接。源点支座/点荷载仅保留原节点，体力密度与边牵引强度正确传递；不猜测整边约束。

AnalysisMesh可选generation扩展记录原/生成canonical、生成hash、单元和荷载来源、节点坐标权重；空字段省略，旧显式JSON/hash兼容。生成DOF独立，权重不产生位移MPC。原几何source_map与生成canonical的EntityMap/编译DOF语义明确分开。详细公式、输入与边界见[生成语义](../docs/generated-mesh.md)。

86网格专项已通过（43旧显式+43新生成），包括双formulation/Q4/CST解析应力、2材料伸长、n=2/4/8自重收敛、合力/力矩、4种源边起点、相邻/凹拼接、尺度/大坐标、预算/版本/不支持域拒绝、内容重hash篡改及旧文件兼容。首轮81项68通过/13失败来自测试比较未规范化集合顺序及误拼既有HOLES错误code；按canonical hash/既有code修正后通过，未修改求解器或放宽质量容差。

174源Windows/Linux目标strict mypy、153schema/44HTTP路径/188TS、base/full复用非editable安装、70前端/5API示例/local构建及6组实际安装CLI mesh-check/plane-solve/plane-check已通过。最终回执生成器只接受实际成功JUnit/数据库回执；不把代码文件生成当作验收。

首轮真实PG `.pg-test/run-f351311f3e194b5bafc82685f70bf49c` 在第2项Worker场景出现Windows native access violation，exit3221225477/未超时/stopped=true，JUnit不完整，不能计为测试通过。日志/回执/失败data全部保留，原生根因尚未确认；保持实现/断言不变、无并发重负载重跑6项，不以放宽超时或忽略结果处理该异常。最终成功及复现情况待回填。

真实SDK/ASGI发布/下载/租户隔离后，将generated canonical明确另存为新revision并交既有冻结plan/安装Worker求解。新revision编译hash应相应改变，结果依来源map映射回原几何；没有冒称plan直接消费mesh artifact。下一仍为M21冻结plan mesh引用及边界member兼容分裂；洞口/任意CAD未启用，不跳M22。3D继续PyniteFEA3.2.0，自有程序/M24延期；G1/G2原边界保持。无提交/推送/部署/新聊天/子代理。

无并行重负载重跑 `.pg-test/run-4abe4b1f07fd457caf866aa1bc36f9db` 未复现native异常，四种生成/真实SDK/独立revision/Worker/结果回源均通过；两项坏网格测试因错误使用json[error][code]而失败。按既有API顶层json[code]修正测试，不改产品错误协议/鉴权；该轮4通过/2失败及数据库保留，不能当最终全绿。六项整轮再次运行，随后完整普通回归。

修正顶层code断言后，`.pg-test/run-92625ad5c34241608a3a2f54f55d3958` 六项单轮全过（console84.17秒），exit0/未超时/stopped/data removed。未改变测试物理输入、产品代码、权限门禁或数值容差；native异常未再次复现，但原始根因仍未确认。最终完整普通与54项相关PG回归尚在收尾。
