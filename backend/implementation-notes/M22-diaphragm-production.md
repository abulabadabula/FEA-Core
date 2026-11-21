# M22 XY diaphragm生产接线

日期：2026-10-27。状态：本子阶段 **READY_FOR_REVIEW**；M22整体 **PARTIAL**，非ACCEPTED。下一Body独立门控。

显式native-diaphragm-2d/diaphragm_xy_2d绑定冻结plan、专属raw、独立共享M11质量与原子Worker发布。参考RZ的几何力臂约束力矩和从节点独立转角、物理支座反力使用正确字段/mask。复用既有隔离/队列/权限/fencing，无新增路由或迁移。数学及接口见[文档](../docs/diaphragm-production.md)。

1331完整普通（JUnit217.351秒）+159真实PG17.11专项（JUnit828.902秒）+70前端+5API示例/local构建全部通过，0失败/错误/跳过；349收集/190明确deselected，browser未收集。

- 44个新增普通测试；85个楼板/Equal生产针对测试通过，涵盖12类解析、冻结绑定、向量/矩阵/映射篡改、预算、策略/组合拒绝、能力校准失败关闭与真实CLI。
- 新15项真实PG专项（132.59秒）通过，成功run `run-7afa785600434a9c9f684096fcbbf4a8`；九组真实安装Worker发布、幂等提交、原revision不变、字段分量/分页与跨租户拒绝、机构失败、最终发布fence撤权以及四类未支持请求无任务。
- 最终159项PG覆盖楼板/Equal/native/Pynite/M07/Worker/plane/mesh/共享质量，成功run `run-88d426ca587640a19fa888056db25a59` exit0/未超时/stopped/data removed。不是完整数据库或实际browser重跑。
- 九组真实上下文/数据库结果和发布观察已捕获，再由安装包Windows隔离runner及安装CLI分别验证；原raw未认证，必须通过独立质量后才能发布。见[数据](../examples/diaphragm-production/README.md)和[回执](../examples/diaphragm-production/acceptance.json)。
- 199源Windows/Linux目标strict mypy、Ruff317文件、178schema/44路径/213TS、67包锁、base31/full52非editable安装及199源字节一致通过；Linux仅静态检查。70前端、5API示例和local构建通过，保留既有大chunk提示。

校准发现多给定位移输入顺序与Planner规范排序不同，校准改用plan内冻结settings重编译；未放宽compiled hash、原始revision或数值检查。源树`sha256:8ab20036b2c7728087dfaae6403fc517ed8eac42d9e1fc762d95a22d16566a76`；Pynite engine SHA仍`sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4`。

默认allowlist为空。Body、重叠/混用组、组合/包络、plane/shell/3D MPC保持关闭。3D仍PyniteFEA3.2.0，自有M24延期。G1/G2、实际Linux隔离、云/S3及既有未验边界不变；复用既有环境，无阶段venv、commit/push/deploy。
