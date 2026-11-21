# M22 Body离线验收数据

十组安装CLI二维解析：偏心、无偏心、给定转角、沉降双工况、全给定、释放、局部/全局均布、自重、重合节点刚接；另两组安装CLI三维编译验证自由刚体/非零给定转角。三维未求解，也不声称Worker隔离或生产发布。

`acceptance.json`为验收快照；`replay.json`保存独立手算期望、观察和文件hash。七类非法输入、篡改raw及独立检查输出均保留。θ=1/280、参考约束力矩-75 N·m，与独立转角楼板不同。真实API门控由验收中的PostgreSQL回执记录。

```powershell
.venv/Scripts/python.exe scripts/replay_body.py --python .venv-m20-installed/Scripts/python.exe
```

重放更新raw/check/compiled及replay.json，acceptance.json保留原快照；重放后应重新核对文件hash。旧数学实现pin不能用于新实现重放。[数学与限制](../../docs/body-rigid.md)。M22整体PARTIAL，下一Body二维生产接线；3D仍Pynite且自有M24延期。
