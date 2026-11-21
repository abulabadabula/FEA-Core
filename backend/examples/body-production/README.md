# M22 Body二维生产验收数据

十组真实数据库发布：eccentric、settlement、rotation、fully-prescribed、released、mixed、groups、self-weight、uniform-global、coincident-weld。保留冻结SolveContext、数据库raw/fields/header与发布观察；再由非editable安装Windows隔离runner和安装CLI分别验证，不是mock，不重提旧任务。

acceptance.json为验收快照，replay.json为实际重放观察和文件hash，engine-verification.json含12类独立解析及真实归一化。偏心参考约束M=-75 N·m、从节点M=-125/7 N·m、θ=1/280；释放端内部θ=1/60与Body节点θ=1/180区分。全给定无LU、非零给定位移、多组/组外桁架和重合节点刚接均有实际源数据。

```powershell
.venv-m20-installed/Scripts/python.exe scripts/replay_body_production.py --capture-directory examples/body-production
```

重放更新isolated/CLI输出、测量和replay.json；acceptance.json保留原快照，重放后应重新核对hash。旧实现pin不能用于新实现。原始数据为合成SI算例，无真实客户模型或数据库凭据。见[生产契约](../../docs/body-production.md)。M22整体PARTIAL，三维Body/Pynite及其他未验连接保持关闭；3D内核未改，自有M24延期。
