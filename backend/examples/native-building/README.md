# 三层静力复现

`columns.json`：三层双柱连续悬臂，解析楼层位移和层间位移角。
`frame-wall.json`：四柱、周边梁、两片正交墙、三层刚性楼盖及屋顶扭矩。
`rigid-gravity.json`：同一框架墙体系加完全刚性端区、自重及杆件均布荷载。
对应 `*.request.json` 明确选择自有内核和楼层/墙肢输出。
对应 `*.results.json` 保存实际安装版 CLI 的楼层与墙肢结果，包含控制点元数据。

在 backend 目录执行，例如：

```powershell
.venv/Scripts/python.exe -m fea_backend.cli solve-model examples/native-building/frame-wall.json --engine native-connected-3d --request examples/native-building/frame-wall.request.json --normalize
```

`scripts/replay_native_building.py` 在无 Pynite 的已安装 wheel 环境复现 CLI 与
实际 Windows 隔离 Worker；`installed-replay.json`、`ordinary-tests.xml` 和
`acceptance.json` 记录本阶段实际结果。旧阶段回执不覆盖。
这些是静力算法基准，不是已通过设计审查的工程模型。
