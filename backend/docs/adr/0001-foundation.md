# ADR 0001：首期基础决策

日期：2026-10-22。实施默认值；未代表用户验收整个后端。

1. Python 3.12，src 包布局，uv 真实 lock，FastAPI/Pydantic。当前 Windows Python 为 3.12.10；Linux 交给 CI，未执行不得称已验证。新增数学依赖待数值模块时单独锁定/验证，不提前安装可选引擎。
2. Source document 原始字节 SHA-256 与 canonical SI hash 分离。revision 冻结模型、库、函数；plan 冻结分析和引擎；analysis model 由 M07 编译，result 由 M11 恢复。不可将渲染网格当分析网格。
3. 内部 N/m/kg/s/rad/Pa。历史 profile 版本固定转换；旧几何不猜重力/密度/新荷载。缺 J 定位并阻止空间梁计划；只对圆/圆管推导 J，其他形状需要明确来源。
4. 截面几何宽度对应梁局部 y、高度对应局部 z，因此几何 Ix → 梁 Iy，几何 Iy → 梁 Iz。rotation 采用绕 I→J 的右手正角，degrees → rad。前端尚无已实现的空间求解轴约定；此映射是显式公共约定，M10 必须做非正方形双向弯曲/旋转验证，不把转换单测当数值验收。
5. PostgreSQL 同时提供不可变版本元数据与持久队列；不引入 SQLite/Redis 替代真相。API/Worker 分离，Windows spawn，lease/fencing 与一次可见发布。后续吞吐证据才决定消息代理。
6. summary 入库；float64 工程结果、float32 显示缓存分离，通过私有 artifact manifest 关联 revision/plan/attempt。M36 备份必须覆盖数据库与 artifacts。
7. local 默认 loopback，未来本地主体/随机 token；local-team/cloud 要求显式身份/数据库设置。无 Supabase/AI 不影响基础 CLI 和存活接口。身份尚未实现，不能开放模型接口。
8. 首期自有 2D 桁架/EB 梁与经验证 Pynite 3D frame 子集；FEMaster 可选。没有已验证 adapter 前 capabilities 为空；保留 unsupported 对象，绝不删对象再求解。

后续迁移：schema 不兼容时新版本+显式 migration；新增引擎要官方版本/许可证、平台与独立基准证据；已有个人代码提供后优先适配。规范验算、shell、动力、优化仍遵循各自 Gate。
