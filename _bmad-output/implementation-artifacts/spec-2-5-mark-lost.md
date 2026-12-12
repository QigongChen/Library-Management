---
title: 'Story 2.5 登记遗失并结束借阅'
type: 'feature'
created: '2026-12-12'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: 'f9270c3bcd3b156f682d9ed576b4ea281cdb4f6a'
story_key: '2-5-登记遗失并结束借阅'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/epic-2-context.md']
---

<frozen-after-approval reason="待确认实施规格">

## Intent

管理员确认在借图书遗失并声明操作者，结束借阅、释放额度，保留原借阅和操作证据。

## Boundaries & Constraints

沿用 FR-10、AD-2/3/4/6/7/8、统一 execute/query、三资源版本及原号收据。锁内重读，仅更新结束状态、服务端时间、册况及相关版本。审计保留实际变更前后值、账号和管理员快照。遗失仍计有效总册，但不可借或修复。完整历史页属 E3，统计页属 E4；无找回、赔偿、删除、迁移或演示库操作。

## I/O & Edge-Case Matrix

| 场景 | 输入/状态 | 结果 |
| --- | --- | --- |
| 成功 | 有效 ACTIVE、册非 LOST、三版本一致 | Loan/Copy 均 LOST，ended_at 为锁后时刻，三版本各加一；原学生、借期、续借次数保留 |
| 查询 | 遗失原借阅曾逾期 | 释放一笔额度，退出当前逾期；仍查到书目、学生、日期和遗失时间，册不可借且计入有效总册 |
| 拒绝 | 非 ACTIVE、已遗失册、失效资料、旧版本 | ALREADY_ENDED、COPY_UNAVAILABLE、NOT_FOUND、STALE_VERSION；无持久变更；先版本后领域 |
| 身份/格式 | 匿名、缺管理员/CSRF、额外或重复字段、篡改ID | 拒绝；合法原号和内容保留，身份失效可补选 |
| 竞争/故障 | 两连接同步遗失与归还，或收据写入故障 | 恰一种结束成功；失败整体回滚 |
| 重试/重启 | 同号同内容或不同内容 | 原收据或幂等冲突；新进程原号重放不重复操作 |
| 修复 | 对已遗失册提交 REPAIR | 拒绝，仍 LOST |

</frozen-after-approval>

## Code Map

- `loans/models.py` 已支持 LOST，无需迁移；`commands.py` 复用借阅加载、三版本校验及 Mutation。
- `library_core/{commands,queries}.py` 已提供事务、时钟、收据和只读快照，保持接口。
- `loans/views.py` 共用确认按命令小写定位查询及模板；选用 `mark_lost_form`、`mark_lost.html`，避免额外映射。
- `catalog/queries.py`、`students/policies.py` 已从有效册及 ACTIVE 派生口径，无需新增计数器。

## Tasks & Acceptance

- [x] `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：先补确认查询结构和遗失领域优先级。
- [x] `loans/{commands,apps}.py`：注册 MARK_LOST，仅 loan_id；按现有优先级复核，关联 COPY/STUDENT、保存最小快照和三资源结果。
- [x] `loans/queries.py`：增加 mark_lost_form 和 can_mark_lost；复用单快照投影。
- [x] `loans/{forms,views,urls}.py`、`templates/loans/{mark_lost,records}.html`、`templates/accounts/home.html`：接入 GET/POST `/loans/:id/lost`、显式确认及管理员、北京时间、原号恢复和303收据；列表区分遗失与归还。
- [x] `loans/tests/test_lost.py`：覆盖矩阵、全状态比较、精确审计、真实CSRF表单、文件库双连接竞争、故障回滚及进程重启。
- [x] `README.md`、本规格、`sprint-status.yaml`、`story-2-5-verification.md`：记录结果与人工步骤，交付时 review。

Given 活动借阅，When 遗失，Then 额度释放且信息可追溯（AC1～3）。Given 非法或无权限请求，When 提交，Then 无部分变化（AC4/7）。Given 双端结束竞争，When 同步提交，Then 恰一种成功（AC5）。Given 原号重试或遗失后修复，When 处理，Then 原收据或拒绝（AC6/8）。

## Implementation Notes

2026-12-12，用户明确批准规格并要求继续开发；冻结区自此只读。基线沿用当前 HEAD。现有规划文件是上轮规格准备的改动。

2026-12-12，实现完成：沿用统一execute/query、确认页面和原号恢复流程。没有迁移，没有演示库变更。遗失操作仅改结束状态、锁后时间和册况，三资源版本递增；列表单独展示遗失时间。人工验收待执行，状态review。

## Spec Change Log

## Review Triage Log

| 来源/发现 | 判定 | 证据与处理 |
| --- | --- | --- |
| Blind 1：遗失/续借及双遗失竞争缺验证 | low / patch | 现有竞态仅 RETURN/MARK_LOST。补充独立连接的两种命令组合，核对单一成功、版本及结束/借期状态。 |
| Blind 2：北京午夜两侧缺验证 | low / patch | 目前只有次日00:01单点；补到期当日最后一刻与次日，核对遗失时间和曾逾期提示。 |
| Blind 3：另一笔仍逾期缺验证 | medium / patch | 现有成功例另一笔未逾期；补遗失一笔后另一笔仍阻断新借及续借的真实命令链。 |
| Blind 4：遗失后借出写入口缺验证 | low / patch | 现有只断言查询不可借；补实际BORROW拒绝遗失册，并验证释放额度后可借其他完好册。 |
| Blind 5：提交成功但响应失败缺HTTP恢复验证 | medium / patch | 现有BUSY模拟发生在execute前；补实际提交后模拟响应异常，再查询收据并重放原POST，核对不重复。 |
| Blind 6：子进程普通assert可能被优化移除 | medium / patch | 子进程继承环境，PYTHONOPTIMIZE可移除三处状态检查；改为始终执行的显式条件失败。 |
| Blind 7：运行证据仅位于忽略的.local | medium / patch | Git diff不包含所引日志；在implementation-artifacts保存经核对的实际结果摘要与双端竞争响应，供随代码核验。 |
| Blind 8：冻结标记仍称待确认 | low / rejected | 标记是规格原文，用户批准已明确记录在Implementation Notes且当前状态in-review；按工作流拒绝以修改本次冻结规格为修复的发现，保留批准时正文。 |
| Gap 1：活动借阅列表入口缺正向验证 | medium / patch | 独立确认查询为true及结束列表为false不能捕获列表始终false的回归；补真实列表链接及可提交确认页断言。 |

Edge Case Hunter 未报告发现。其余发现为局部验证与证据补齐，不增加公开接口或变更冻结业务规则。

上述patch均已落实并经父流程核对：专项12项通过，PYTHONOPTIMIZE=1下重启1项通过；随后父流程完整回归204项通过（158.941秒）。三组竞态、午夜、剩余逾期、真实借出与已提交响应异常恢复均在最终全套中执行通过，无延期项。

## Verification

运行 `manage.py check`、`manage.py makemigrations --check --dry-run`、`manage.py test --noinput --verbosity 2` 及 uv 依赖检查。测试使用隔离文件库，记录实际 Python/Django/SQLite 版本。人工核对确认、收据、遗失列表及退出保护；未实际执行不记通过。

实际结果：check、迁移检查、uv依赖检查通过；Story2.5新增7项聚焦测试通过（4.562秒），全量199项通过（146.795秒）。实际Python3.14.8、Django5.2.20、SQLite3.53.1；规划Python3.14.11尚未实测。双连接竞争输出、故障回滚、新进程重放、真实CSRF及逐项证据见 `story-2-5-verification.md`，完整输出 `.local/story-2-5-full-output.txt`。人工确认、收据、列表和退出保护尚待执行。

审查修正后的最终结果：父流程完整运行204项，全部通过（158.941秒，退出码0）；check、迁移漂移、uv依赖及diff检查再次通过。逐项结果与竞态响应见[最终验证证据](story-2-5-final-verification.txt)，人工步骤见[验证记录](story-2-5-verification.md)。按BMAD步骤5将Build规格标为done，表示实现及审查交付完成；故事冲刺仍为review，等待人工验收，不表示人工步骤已通过。
