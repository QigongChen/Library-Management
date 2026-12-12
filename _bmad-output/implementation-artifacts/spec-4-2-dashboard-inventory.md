---
title: 'Story 4.2 核对首页四项统计与库存明细'
type: 'feature'
created: '2026-12-12'
status: 'in-review'
route: 'oneshot'
review_loop_iteration: 0
baseline_commit: '4e7f67c3edb33ae6767ab7d80452491a8995f24e'
story_key: '4-2-核对首页四项统计与库存明细'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/epic-4-context.md']
---

<frozen-after-approval reason="用户要求继续开发4.2，沿用已确认故事、统计口径和R13约束">

## Intent

在登录后的首页展示四项库存统计：总册数、可借册数、在借册数、当前逾期笔数，供管理员按明细核对库存差异和待催还数量。四项值与 `as_of`、`today` 由统一 `query('dashboard', {})` 在单次只读快照内物化，页面只负责展示，不提供排名、评价或学生联系方式。

口径按 R13 固定：总册为 `is_effective=True` 的实体册（含破损与遗失）；可借为有效且 `GOOD` 且无 `ACTIVE` 借阅的册；在借为有效学生与有效实体册上的 `ACTIVE` 借阅笔数；当前逾期为 `ACTIVE` 且 `due_on` 早于服务端北京 `today` 的笔数。逾期按笔计，与 4.1 名单的 `total` 同口径，便于交叉核对；已归还、已遗失、`VOIDED` 及续借未到期的借阅不进入逾期。业务日期一律取服务端北京时间，浏览器时区不参与计算；`dashboard` 不返回明细，也不写任何业务、审计、收据或版本记录。

同日撤销后的恢复口径以夹具验证：`VOIDED` 借阅与 `is_effective=False` 的建档不计入四项。真实撤销命令属 E3（3.3），当前分支尚未实现，本次不冒充已完成联调，合并后再复验。

范围限 4.2：新增只读查询与首页统计区块，无模型迁移、无演示库变更、不修改 4.1 页面，也不调用 4.1 页面取数。

</frozen-after-approval>

## Implementation Notes

- 无不可逆操作，属既有合同下的只读统计加首页展示，采用 oneshot 流程；未启用完整三路审查，只做一次独立复核。
- 查询落在 4.1 已建的 `reports` 包：`reports/queries.py` 增加 `dashboard`，`reports/apps.py` 注册 `QUERY_POLICIES['dashboard']`。四项在同一 `transaction.atomic(using='read')` 内完成（`library_core.query` 已保证），避免四项分属不同快照。
- 首页属 A 负责的 `accounts`，本次仅做两处必要共享改动：`accounts/views.py` 的 `home` 改为通过 `query('dashboard', ...)` 取数并加 `never_cache`，`templates/accounts/home.html` 增加四项统计区块。页面不直接触碰 ORM，符合 R01。
- `dashboard` 拒绝任何筛选字段与多余参数，与既有查询的未知字段处理一致；未登录、已退出、失效会话分别由 `login_required` 或 `AUTH_REQUIRED` 拦截，不返回任何统计值。
- 视图错误处理沿用 4.1 模式：`AUTH_REQUIRED` 重定向登录，其他 `DomainError` 就地渲染提示，不把异常值写进模板。
- 验证覆盖六条 AC：空库与全撤销、库存对照、七行操作样例、跨日与时区、并发读写快照、回滚与三类无效会话，并断言首页实际渲染四项数值。
- 实现完成后 `reports` 专项 14 项通过（5.058 秒），随后全量 231 项通过（188.633 秒，退出码 0，未跳过测试）；`check` 与迁移漂移检查通过，无新迁移。证据见[验证记录](story-4-2-verification.md)。
- 本机 Python 3.14.8、Django 5.2.20、SQLite 3.53.1；目标 Python 3.14.11 仍只在架构层面确认，本故事未复验。
- 暂无人工浏览器验收结果；真实 UNDO 联调按并行边界等待 3.3 合并，本次不冒充已完成。

## Review Triage Log

| 发现 | 判定与证据 |
| --- | --- |
| 1 四项分次取数会跨快照混用 | high / patch：初版用例每个字段重跑一次 `query`，实测得到 `(6,3,1,0)` 与 `(6,2,2,1)` 混排，正是 AC-4.2.5 禁止的状态。改为一次 `query` 返回四项，并保留并发用例固定该约束，实测 `before=[6,2,2,1]`、`after=[6,3,1,0]`。 |
| 2 审计模型禁止删除导致行样例重置失败 | medium / patch：`reset()` 调用 `.delete()` 被 `TypeError: 审计记录不可删除` 拒绝；七行样例改为七个独立用例，各自从清空的库开始，不使用级联删除，也不削弱审计不可删除的约定。 |
| 3 首页改为读快照后 accounts 测试缺库声明 | medium / patch：`AuthenticationTests` 未声明 `read`，Django 抛 `DatabaseOperationForbidden`，首页返回 500；补 `databases = {'default','read'}` 后 43 项原有的 accounts 测试全部通过。 |
| 4 真实撤销命令不可用 | low / accept：E3 未实现，4.2.3 的撤销恢复以夹具形态验证，并在验证记录中注明待 3.3 合并后复验，不用夹具冒充联调结论。 |
