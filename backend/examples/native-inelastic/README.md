# 时程、端铰、分层壳及推覆示例

`scripts/replay_native_inelastic3d.py` 生成真实JSON请求与结果。
frame包含模态时程、循环塑性铰、位移推覆和非线性直接时程；layered-shell包含
两层J2壳的位移控制屈服加载。初始几何、材料及质量均在请求中显式冻结。

```powershell
.venv/Scripts/python.exe -m fea_backend.solvers.native.advanced3d.inelastic_api `
  examples/native-inelastic/frame.request.json new-result.json
```

输出文件必须尚不存在。Schema为InelasticDocument.schema.json，实际安装回放记录为
installed-replay.json，源码/验证回执为final-source.json和acceptance.json。
本轮不修改生产API。完整数值语义和限制见[使用说明](../../docs/native-inelastic-3d.md)。
