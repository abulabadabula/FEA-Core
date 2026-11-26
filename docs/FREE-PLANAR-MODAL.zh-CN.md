# 二维模态与勾选式混合分析

状态：本地实现与验证，不代表已经推送、部署或修改线上数据库。

## 操作与流程

在 2D / 3D FEA 的 Analyze → Run Analysis 中，勾选 Static analysis、Modal analysis，或同时勾选两项。静力工况逐项勾选；模态的 Mode count 和显式质量来源在同一窗口设置，Apply modal request 将参数保存到当前模型。Define → Modal mass and modes 也可打开设置，调整模态参数时保留已选静力工况。

一次运行最多选 5 个任务，包含至多一个模态工况。两个静力工况加一个模态会计入 3 次准入，按静力、模态顺序执行，不并发占用 Sandbox。前项确认成功后立即衔接下一项；失败、页面隐藏、额度拒绝、输入变化或提交不确定时暂停后续任务。刷新不自动提交，恢复复用原计划、hash 和幂等键。

一次 `analysis-preparation` POST 同时传当前源文档、静力 case_ids 和可选 modal 定义。纯模态允许空静力列表，总任务仍为 1–5。服务器核对模态定义与保存模型 metadata 完全一致，保存一次、按需冻结一次网格，在同一计划事务中审核全部任务。计划失败不保留部分计划、不创建任务或 VM；已经保存的模型确认仍返回。后续逐项调用原 analysis-jobs 接口，POST 前持久化独立幂等键。模态不注入静力后处理参数，恢复记录包含分析类型。合并准备减少请求窗口消耗，不提高既有调用限额。

后处理目录可以切换本次静力与模态结果。右侧提供模式/节点树，左侧显示频率、周期、参与质量及归一化值，原模型 Canvas 显示振型。缩放和动画仅改变本机显示，不改变工程数据。沿用最多 6 个模式、8 MiB 的会话缓存。

## 二维计算边界

二维模型保留实际 XY 平面和 UX、UY、RZ 自由度，复用二维稀疏刚度组装、物理平移集中质量、齐次支座消元、倒数特征值算法及独立谱校核。不会转换成三维或补虚拟转动质量。支持 Euler–Bernoulli 框架、桁架及 CST/Q4 平面应力/应变单元。有效且引用完整的显式模态定义允许纯模态模型通过通用模型检查，无需虚构静力源工况。

二维杆端释放、二维 MPC 和非零强制位移尚未通过本次模态资格，明确拒绝。命名 Mass Sources / 动力工况的旧编译限制保留；本次运行使用模态窗口内的显式质量和阶数，不静默读取另一套质量定义。荷载换算质量须明确模式、投影方向及重力，避免重复自重；不可用的 Z 激励质量保持 unavailable。

为兼容已批准环境清单，沿用 native-modal-3d 标识，新增 dimension=2 的 native-dense-modal-planar/1 规则。二维在线入口必须看到实际二维模态能力，不能凭三维规则或环境开关开放。

## 免费与发布审计

仍限 6 阶、600 个约束后自由度、1000 个源/网格节点、2000 个单元、6000 个物理自由度、30 秒、512 MiB、1 MiB 输入/结果、一个运行任务。二维静力原 300 DOF 限额不提高。账号每日 20、全站每日 30、每月 80 次和 VM/CPU/内存/consumer 月预算均不提高、不重置。原审批和快照时限不延长。谱、时程、非线性和服务端导出不在线开放。

固定资格仅在本地生成，API/子进程只读来源绑定记录。wheel 复用原依赖，保留前一 SHA 备份，不创建新依赖快照。下列手动发布脚本尚未在线执行，旧三维模态脚本保留：

| 文件 | 仅允许的更改 |
| --- | --- |
| backend/deploy/cloud-planar-modal.sql | 已暂停、无活动任务、profile/snapshot/旧或新 SHA 匹配后，替换私有预算谓词的运行包绑定；上限和 PUBLIC 撤权不变 |
| backend/deploy/cloud-planar-modal-runtime.sql | 同样守卫下只更新 FEA 单例的 approved_runtime_sha256，保持暂停 |
| backend/deploy/cloud-planar-modal-resume.sql | 两个部署 READY、发布前本来接收计算且原审批/快照仍有效时，显式恢复 accepting |
| backend/deploy/cloud-planar-modal-rollback.sql | 已暂停、无活动任务时恢复上一版三维模态谓词和 SHA，保持暂停；再恢复原前后端部署 |

这些 SQL 不增删业务表、用户数据、Auth、RLS、角色、扩展、Cron、Storage 文件或使用记录。短暂任务表锁不修改任务行。必须在显式事务、授权手动发布中执行，不由 Git、构建或启动执行。函数保持私有 fea schema、固定 search_path，不增加权限。参考：[Supabase Database functions](https://supabase.com/docs/guides/database/functions)。

每次推送、部署及线上配置变更前，重新阅读 FREE-TIER-OPERATIONS.zh-CN.md 并执行对应 preflight。禁止 Actions、Git 自动部署、线上自动测试及付费操作。线上验收由用户手动完成。
