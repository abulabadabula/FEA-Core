# M22 XY diaphragm生产验收数据

九组真实数据库发布：eccentric、settlement、rotation、fixed、released、mixed、groups、self-weight、uniform-global。保存冻结SolveContext、数据库raw/fields/header和发布观察，再由非editable安装的Windows隔离runner重放及CLI归一化；不是mock，也不重提旧任务。

`acceptance.json`为验收快照，`replay.json`为重放观察与文件hash，`engine-verification.json`含12类独立解析和实际归一化校准。源/plan/attempt及原始向量/矩阵保留在各组JSON。参考力矩-700/9 N·m、从节点UX=-1/90m/UY=1/180m，非零给定位移和全给定/无LU模型也保留。

```powershell
.venv-m20-installed/Scripts/python.exe scripts/replay_diaphragm_production.py --capture-directory examples/diaphragm-production
```

重放会更新isolated/CLI输出、测量和replay.json；acceptance.json保留原快照，之后需重新核对hash。旧实现pin的plan不能在改动后直接重放。更完整的语义和限制见[生产文档](../../docs/diaphragm-production.md)。整体M22仍PARTIAL，下一Body；Pynite3D内核未改。
