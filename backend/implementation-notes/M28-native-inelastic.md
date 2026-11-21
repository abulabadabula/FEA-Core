# 时程与材料非线性扩展

2026-10-31。按用户要求扩展时程、塑性铰、分层壳、推覆及非线性分析。
新增 `domain/inelastic3d.py`、`native/advanced3d/{materials,inelastic_model,nonlinear,time_history,inelastic_api}.py`。
上一阶段261个应用源文件字节保持不变；仅增加内核、必要契约、测试、回放及说明。

实际功能包括线性模态时程、双线性随动硬化串联端铰、厚度积分的平面应力J2金属壳、
重力预加载/荷载或位移控制推覆、同一本构上的非线性直接时程。试算与提交分离，
支座/MPC作用独立恢复，失败不发布成功结果。当前是本地数值子阶段，
生产HTTP/Worker/query、塑性与几何二阶耦合、RC损伤与混凝土本构等仍待专门交付。
详细范围见[契约](../docs/native-inelastic-3d.md)。

22项新专项通过；新旧三维梁壳数值回归、双平台类型、无Pynite安装版回放等
最终结果以 `examples/native-inelastic/acceptance.json` 的实际记录为准。
未把本地CLI子进程复现当作生产Worker/真实PG验收。M26/M28及一般非线性总体PARTIAL。

最终验收：三维梁/壳数值回归589项全部通过（包含22项新专项），JUnit 292.012秒；
Ruff/格式269文件通过，Windows/Linux严格mypy各267源文件通过。
两组无Pynite非editable安装版文档回放通过，覆盖模态时程、铰循环、位移推覆、
非线性直接时程及分层壳塑性路径，CLI与直接Python结果一致。
源码、wheel及安装目录的267个应用源文件逐字节一致；复用既有基础依赖，
仅替换应用包。未重跑整个普通测试集合，也未运行PG/生产Worker验收。
本地数值子阶段READY_FOR_REVIEW，整体模块PARTIAL。
