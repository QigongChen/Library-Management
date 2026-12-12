---
title: 'Story 2.2 看懂借阅资格拒绝原因'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: 'b308f881c9f0688a785376e0fbae3b48ff8b95ae'
route: 'dispatch'
review_loop_iteration: 0
story_key: '2-2-看懂借阅资格拒绝原因'
context: ['_bmad-output/implementation-artifacts/epic-2-context.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

管理员在借出前及借出被拒时能看懂学生资格：区分额度已满和当前逾期，看到相关到期日，知道须先处理逾期或释放额度。复用Story 2.1借出流程及统一execute/query，不新增独立写入口。

## Boundaries & Constraints

始终从ACTIVE借阅推导资格，最多两笔；到期日早于服务端北京时间今天才逾期。查询沿用同一只读快照及时间，提交仍在IMMEDIATE写事务中读取最新资格；旧页面不作为授权依据。保留既有版本冲突优先级，同步满额与逾期时优先解释逾期。所有入口先鉴权，拒绝不得改变任何业务状态、版本、审计或成功收据。

不实现续借、归还、遗失或撤销，不迁移或修改演示库，不提交或推送。自动验证及内置评审后等待人工验收，不提前标done。

## I/O & Edge-Case Matrix

| 场景 | 输入或状态 | 预期与错误处理 |
| --- | --- | --- |
| 满额 | 两笔ACTIVE且无逾期，再借完好可借册 | 409 LIMIT_REACHED，中文明确额度已满、上限两册 |
| 逾期 | ACTIVE到期日早于北京今天 | 409 OVERDUE_BLOCKED，中文解释当前逾期阻断并列相关到期日 |
| 同时阻断 | 两笔ACTIVE且至少一笔逾期 | 保持逾期优先，预览仍说明实际在借数量 |
| 到期边界 | 今天到期、其他条件满足 | 不判逾期，尚有额度时可成功借出；次日阻断 |
| 旧页面 | 预览后其他窗口改变借阅及版本 | STALE_VERSION先要求刷新；最新版本下仍由写核心拒绝不合格借阅 |
| 已结束记录 | RETURNED、LOST、VOIDED且日期已过 | 不计额度或当前逾期，不列为阻断日期 |
| 身份失效 | 匿名或退出后请求预览、提交、失败详情 | 转登录或统一鉴权失败，无学生、借阅、日期泄露 |
| 无副作用 | 资格拒绝或只读预览 | 学生、册、借阅、版本、操作及收据均不变 |

</frozen-after-approval>

## Code Map

- `loans/commands.py`：Borrow.apply已有版本、册况、逾期、额度顺序；补齐拒绝解释，复用锁后identity.occurred_at，不在错误页另查数据库拼接旧事实。
- `students/policies.py`：loan_projection_source及project_student已有ACTIVE数量和has_overdue，可扩展物化的到期日及资格解释；保持既有字段兼容。
- `loans/queries.py`：borrow_form复用学生投影，与册、版本共用query快照。
- `loans/views.py`、`templates/loans/{select,confirm,error}.html`：现有鉴权、中文错误码显示、原号重试和版本提示，复用这些入口展示解释。
- `library_core/`及TEAM-CONTRACT：统一时间、只读连接、事务、错误与幂等边界，不另造资格计数器。

## Tasks & Acceptance

- [x] `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：先记录新增只读投影字段及语义，保留原字段与写协议。
- [x] `students/policies.py`、`loans/commands.py`：统一资格解释的日期和优先级，读写各自在现有快照内获取事实，生成中文原因与ISO到期日期。
- [x] `templates/loans/{select,confirm,error}.html`、`loans/views.py`：预览明确额度、逾期相关日期；提交拒绝明确原因，版本冲突提示刷新；保留鉴权、转义及保号恢复。
- [x] `loans/tests/`及受影响学生测试：验证矩阵，覆盖真实HTTP、写核心、北京跨日、多笔逾期、已结束过滤及无副作用。
- [x] `_bmad-output/implementation-artifacts/story-2-2-verification.md`、本规格、`sprint-status.yaml`：保存命令、结果、六项AC映射及人工验收步骤。

验收：Given两笔活动借阅，When再借，Then页面明确LIMIT_REACHED（AC1）。Given当前逾期，When再借，Then显示OVERDUE_BLOCKED和相关到期日且状态不变（AC2）。Given今天到期且其他条件满足，When借出，Then成功（AC3）。Given旧页面后状态变化，When提交，Then服务端拒绝不合格请求（AC4）。Given未登录或会话失效，When请求资格或失败详情，Then不泄露敏感资料（AC5）。Given资格拒绝，When比较前后数据库，Then全部业务、版本、日志和收据不变（AC6）。

## Implementation Notes

用户批准后完成实现及三路评审修正。复用既有views/error模板，无需新增查询或迁移。最终171项全套测试通过（141.800秒），配置及迁移漂移检查通过；人工尚未验收，保留in-review，未提交推送。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 证据及处理 |
| --- | --- | --- |
| blind-1 完整副作用断言 | medium / patch | 原state只计数和版本，已补所有业务/审计/收据模型完整字段前后对比。 |
| blind-2 结束记录仅纯函数覆盖 | false | 原test_ended_past_due_loans_do_not_consume_quota_or_current_overdue已持久化三种结束记录，真实query和借出均验证不占额度及不逾期。 |
| blind-3 次日写核心覆盖 | medium / patch | 已补北京午夜后真实写核心OVERDUE_BLOCKED及完整无副作用断言；保留原到期当天成功测试。 |
| blind-4 交付证据缺失 | low | 属交付阶段未完成记录，当前补交付文件；不作为回退业务设计发现。 |
| blind-5 实施记录未填写 | low | 属当前交付记录同步，按实际完成情况填充，不修改冻结意图。 |
| gap-1 排序重复契约未覆盖 | medium / patch | 已补真实borrow_form和确认页倒序输入、重复日期与完整数组/展示顺序断言。 |

edge-case-hunter最终返回空发现；初始两个评审因隔离临时路径不可读而未执行，改用共享差异后全部重新完成，无遗漏评审层。无延期项。


## Verification

用`.venv/Scripts/python.exe`执行`manage.py check`、`manage.py makemigrations --check --dry-run`及`manage.py test --verbosity 2`，验证新矩阵与原有回归。人工检查选择、确认、拒绝页的中文原因和日期、退出后的访问限制；未执行的检查如实标明。




## 人工验收结论

2026-12-12（北京时间），用户在本聊天确认人工验收完成，据此将Story 2.2规格与冲刺状态更新为done。E2完成2/5，保持in-progress；2.3～2.5保持backlog。上文待验收表述为交付阶段历史。本次仅同步记录，沿用171项自动测试及三路评审证据，未修改应用代码、操作数据库、重跑测试或提交推送。
