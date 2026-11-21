# 自有三维动力与二阶本地回放

由 `scripts/replay_native_advanced3d.py` 生成三组真实请求与结果：

- `cantilever`：尖端质量、三个有限模态、双方向反应谱和轴压侧推二阶。
- `frame-wall`：三层空间框架、双向剪力墙及刚性楼盖，密度质量/12模态/反应谱。
- `rigid-gravity`：另含刚性端区和原静力自重定义，验证密度质量不重复读取重力荷载。

```powershell
.venv/Scripts/python.exe -m fea_backend.solvers.native.advanced3d `
  examples/native-advanced/cantilever.request.json new-result.json
```

结果文件必须不存在。`AdvancedDocument.schema.json` / `AdvancedResult.schema.json`
是本地接口schema；未修改生产OpenAPI。源代码冻结清单为 `final-source.json`。
最终运行证据见 `acceptance.json` 和 `installed-replay.json`。

这些结果属于本地数值子阶段。不能将它们解释为应用Worker生产发布或ETABS等价验证。
详细数值范围、单位及关闭项见[契约](../../docs/native-advanced-3d.md)。
