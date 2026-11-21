# ADR 0005：纯编译、明确就绪边界与旧 hash 保持

日期：2026-10-22，M07。模块证据见 implementation-notes/M07.md。

1. 验证/编译只依赖 domain/Pydantic/stdlib；身份、读取 revision 与短事务留在 application/infrastructure。读取后关闭 SQL 事务，再编译冻结快照；不运行 solver 或创建 task。
2. 不向旧 canonical 支座加入默认给定位移字段，以免重算历史 canonical bytes/hash。此次非零支座值放入有 hash 的 CompileSettings，仅允许已声明支座的活跃 DOF；M08 plan 必须冻结这些设置。
3. AnalysisModel/EntityMap 保留原导入路径和字段，兼容扩展有默认值的编译数据。实际编译结果具有 compiler/version、revision/hash、settings/hash、compiled hash 和固定 snapshot，不将最小 DTO 实例化当作完成编译。
4. 按相连元素激活 DOF，plane 不生成人工 RZ；frame/plane 共享适当索引。无刚度/未使用 DOF 与刚体运动/真实刚度机构分开，绝不增加弱弹簧、合并节点或删除未知对象掩盖问题。
5. 几何只处理明确 frame 与显式 triangle/Q4 plane；不生成 shell/通用 polygon mesh，不做 MPC/质量/动态近似。后续 extension port 没有生产假 adapter，未实现功能显式阻断。
6. 刚体运动约束秩和单元几何检查不能证明整体 K 可解。报告 compilation_ready 与 analysis_ready/stability_checked 分开，后两项在 M07 始终 false；M08/M09/M10 的能力、稳定性与数值验收仍独立。
7. 发布深层诊断先规范排序，保证 Pointer 对应实际 revision canonical ordering；历史不可变验证证据不回写。新 validate/compile API 报告是本次确定性检查输出，不冒充已经持久化的完整验证历史。
8. 面积/Jacobian 用相对坐标避免大坐标抵消；容差和输入/生成荷载/拓扑预算显式入设置。坐标轴约定固定属于本编译器，不假设自动匹配外部引擎。

没有新第三方依赖或迁移；M06 publication metadata 可冻结本次检查摘要。未来需要保存更多验证历史或计划/编译 artifacts 时应追加所属模块的存储实现，不修改已发布快照。
