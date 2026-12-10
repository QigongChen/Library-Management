# Epic 2 Context: 按规则完成借还及异常处理

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

让管理员能借出、续借、归还、修复破损及登记遗失，同时确保同册唯一在借、学生额度与日期规则在并发/失败下成立。E2依赖E1资料、登录和操作身份；Story 2.1–2.5 已形成草案，等待团队评审；须等 E3/E4 规划完成后由团队决定开始开发。

## Stories

- Story 2.1: 办理借出并保留可重试凭证（草案，待评审）
- Story 2.2: 核验资格并处理学生额度/逾期拒绝（草案，待评审）
- Story 2.3: 按规则续借一次（草案，待评审）
- Story 2.4: 登记完好/破损归还与修复（草案，待评审）
- Story 2.5: 登记遗失并结束借阅（草案，待评审）

## Requirements & Constraints

首次借期14天；续借一次且延长原到期日7天。学生最多两笔 ACTIVE，任何当前逾期阻断其新借和续借。逾期仅当北京自然日超过 due_on 时成立。归还记录时间及状况；破损备注必填并停借；修复不得复活遗失册。遗失区别于归还、结束借阅并保留历史。权限或业务拒绝不得写入部分状态；业务效果和审计/收据必须整体提交或整体回滚。NFR-1须用文件SQLite及独立连接验竞态，不能用内存锁或 TestCase 外层事务声称通过。

## Technical Decisions

所有写入统一经过 commands.py 单命令 IMMEDIATE 事务，timeout=5；锁内重读资格/版本并完成状态、版本、不可变Operation快照、OperationResource及成功收据。default/read 同库；资格读写走default，展示查询只读快照走read。Clock注入；存储UTC aware，业务日期固定UTC+08:00。SQLite部分唯一约束保证同册仅一笔ACTIVE。失败返回TEAM-CONTRACT错误，不展示SQL。UNDO仅E3，状态快照和资源关联必须在E2首次写操作即保存。

## Cross-Story Dependencies

借出依赖E1资料、身份和事务基础。续借/归还/遗失依赖现有ACTIVE借阅和同一共享状态模型；修复依赖 DAMAGED 册况。所有操作共用业务约束与审计模块，页面故事不能另实现规则。

## 当前交接状态

本文件为规划上下文，不是开发完成或验收通过的证明。E3/E4 故事尚待队友细化；实验 A 尚未完成。
