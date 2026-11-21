# M22 Body离线子阶段

日期：2026-10-27。状态：本子阶段 **READY_FOR_REVIEW**；M22整体 **PARTIAL**，非ACCEPTED。下一Body二维生产接线。

显式body_rigid_offline与参考节点元数据采用完整小转角刚体关系u_s=u_r+theta叉乘delta、theta_s=theta_r；原活动2D/3D DOF、稀疏T/非零u0、物理支座及约束作用恢复、质量同余完成。实际离线求解仅二维frame/truss中的框架Body节点，三维只验证编译/动作恢复/变换。没有将Body伪装为楼板；全局转角锁定与局部释放内部转角分开。详见[契约](../docs/body-rigid.md)。

1398完整普通（JUnit213.455秒）+169真实PG17.11专项（JUnit800.203秒）+70前端+5API示例/local构建全部通过，0失败/错误/跳过；359收集/190明确deselected，browser未收集。

- 67个新增Body普通测试：手工凝聚两柱theta=1/280和参考约束M=-75 N·m；沉降双工况、给定转角、全给定无LU、端释放、重合节点刚接、组外原桁架、独立组、均布与自重；源C/原K/f独立积分、兼容/虚功/自平衡与成员恢复；绑定、向量/矩阵/元数据篡改，预算/机构/冗余/冲突/失活拒绝。
- 三维各轴叉乘、原转角锁定、自由/全给定/从节点平移支座的仿射基、原力/力矩对偶和质量矩阵平行轴/能量一致性通过。不是空间结构求解验收。
- 首轮246个Body/Equal/楼板联合测试通过（当时65个Body）；最终完整普通已包括补充2个边界测试。205源Windows/Linux目标strict mypy、Ruff326文件、189schema/44路径/224TS及67包锁通过，Linux仅静态。
- 新10项真实PG API门控（26.67秒）通过：2D/3D、默认/显式策略、沉降、跨租户404、原revision不变、无plan/job/artifact/result；冲突/缺参考也拒绝。早期run `run-a7522e7530d247d0986938b02be6ef50`已停止/data清除。
- 最终169项真实PG覆盖Body与既有楼板/Equal/native/Pynite/M07/Worker/plane/mesh/共享质量；成功run `run-10f6bf74c4fd4b33a7b846e218a3020a` exit0/未超时/stopped/data removed。不是完整数据库或实际browser重跑。
- 10组非editable安装CLI二维解析、2组三维编译、7类非法输入及篡改拒绝通过；[数据](../examples/body/README.md)和[回执](../examples/body/acceptance.json)保存实际输出。离线CLI不声称Worker隔离。base31/full52复用安装，205应用源与工作区字节相同；既有native/Pynite隔离数值与质量smoke通过。
- 70前端、5API示例与local构建通过；保留既有chunk-size提示，无前端GUI重构或新增依赖/迁移。

实现过程中修正局部row变量类型和复制模板的错误code；新增Body DTO的组/方程验证使用索引分组，避免多组时二次复杂度；动作恢复核对物理支座覆盖和有限数组。未放宽数值容差或物理期望。空间QR可稳定选取任意原参考DOF作为基，独立测试按预定刚体运动验证，不假设一定保留三个旋转坐标。

源树`sha256:e5c52af213bfa6fb32b514f56a69f872d8f4d36775ea7e433a22f7d9c32d5488`；求解数学pin`sha256:f29daf9db5e1058f3fce3b58dda5826f00fa7615b779d49ed144d195da3d6e92`，独立检查pin`sha256:7045f7ad0d9e4e0db3ac87e87dc2ad745a51ee83bae8810e0957bbad1f80eb2c`；Pynite engine仍`sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。默认生产allowlist空。Body生产/Pynite/空间求解、plane/shell/solid连接、混用/重叠与组合/包络仍关闭。3D仍PyniteFEA3.2.0，自有M24延期；G1/G2、实际Linux隔离和云/S3等既有边界保持。无新增阶段venv或commit/push/deploy。

一次测试进度读取因自动审批服务用量限制未执行；后台测试正常完成，用户继续后通过正常审批读取成功与清理回执，未绕过审批。恢复后再次确认205源与测试时哈希一致，未无依据重复重型测试。
