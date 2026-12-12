---
title: '3.2 查看撤销依赖和阻断原因'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: '5fe75f689d300d6546b5ce603871d765822ae9ec'
route: 'dispatch'
review_loop_iteration: 0
story_key: '3-2-查看撤销依赖和阻断原因'
context: ['_bmad-output/implementation-artifacts/epic-3-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** 管理员在历史中看到错误记录，却无法知道撤销它是否安全：是否有后续操作依赖同一册或同一学生，恢复原状是否会突破在借唯一、额度或册况限制。盲目撤销会连锁破坏无关记录。

**Approach:** 为单个操作提供只读撤销预览：按操作编号逆序列出共享资源的后续有效操作作为阻断，无阻断时按 AD-5 试算恢复结果并校验同册唯一在借、学生两册上限、破损/遗失册在借三类不变量，返回能否撤销、阻断明细、当前版本与时刻。仅预览，不提交撤销。

## Boundaries & Constraints

**Always:** 只读，经统一 query 与 read 快照，不写任何表、不动版本、不产生收据或撤销记录。依赖与恢复判断只依据操作快照和资源关联，不以当前 Loan 行反推历史。阻断=目标操作编号之后、共享至少一个 COPY 或 STUDENT 资源、未被撤销且非 UNDO 的操作，按编号降序。已撤销目标、UNDO 本身、未知 schema_version、非本故事可撤销类型均返回不可撤销及原因。预览结果不作为提交授权。

**Never:** 不实现撤销提交（3.3）、建档撤销（3.4）、归还/遗失/修复写命令（2.4–2.5）；不改写既有 Operation/UndoRecord；不新增迁移；不自动级联；不把阻断操作当作可批量处理。

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- |
| 有后续依赖 | 同学生后续 120、115，其他学生 121 | `can_undo=false`、`cannot_undo_code='BLOCKED'`、阻断 `[120,115]` 含类型与共享资源，不含 121 | 200，非错误 |
| 同册依赖 | 201 后有 205、209 | 预览 201 得 `[209,205]`；预览 205 得 `[209]` | 200 |
| 依赖已撤销 | 209 已被 210 撤销 | 预览 205 时 209、210 不入阻断且可撤销；预览 209/210 均不可撤销 | 200 |
| 试算违规 | 无阻断，但恢复导致同册重复在借、学生三册或破损册在借 | 阻断为空、`can_undo=false`、原因码 `VIOLATES_RULES` 并指明违规项 | 200，页面无提交控件 |
| 参数与鉴权 | 未知 operation_id、非正数、重复参数、未登录 | 404 `NOT_FOUND`；400 `INVALID_INPUT`；页面引导登录、接口 401 | 不泄漏目标与版本 |

</frozen-after-approval>

## 后续故事扩展（2026-12-12 同步）

上方冻结段保留 Story 3.2 获批时的范围，不代表最终系统仍缺后续能力。Story 3.3 已实现撤销提交，并将恢复后册况改为优先读取目标 `before_fields` 中 `COPY:{id}.condition`，缺少该字段时回退当前册况；Story 3.4 已纳入 `REGISTER_COPY/REGISTER_STUDENT` 建档撤销及同对象重登。最终行为以这两张故事和 [当前接口合同](../planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md)为准。预览依旧只读，不构成提交授权。

## Code Map

- `library_core/queries.py`：query 边界（登录、read 事务、单次 `instant`、物化输出）；策略经 `QUERY_POLICIES` 注册。
- `history/queries.py`：3.1 的快照重放与资源关联取法可复用；不改其输出契约。
- `history/apps.py`、`history/views.py`、`history/urls.py`、`templates/history/records.html`：策略注册、401 处理与页面导航风格。
- `library_core/models.py`：`Operation`（kind/schema_version/before/after_fields）、`OperationResource`、`UndoRecord`（target/undo 各唯一）。
- `loans/models.py`、`loans/commands.py`：`Loan` 状态与不变量、快照键 `LOAN:{id}`、版本键 `COPY:/STUDENT:/LOAN:` 格式。
- `students/policies.py`：两册上限口径（只复用口径，不调用写策略）。

## Tasks & Acceptance

**Execution:**
- [x] `history/undo.py`：实现 `undo_preview(filters, account, instant, today)`——校验 `operation_id`、取目标与资源、判定已撤销/UNDO/类型/快照版本、按编号降序求共享资源阻断、无阻断时按快照试算恢复并验三类不变量，返回合同对象。
- [x] `history/apps.py`：注册 `undo_preview` 查询策略。
- [x] `history/views.py`、`history/urls.py`：新增页面 `/history/<int:operation_id>/undo-preview` 与 JSON `/history/<int:operation_id>/undo-preview/query`，页面登录保护、接口 401，无提交表单。
- [x] `templates/history/undo_preview.html`、`templates/history/records.html`：展示能否撤销、原因、阻断明细与版本；历史条目增加预览入口链接。
- [x] `history/tests/test_undo_preview.py`：隔离模拟操作/撤销数据覆盖下列 AC 与矩阵，不依赖 2.4–2.5 写命令。

**Acceptance Criteria:**
- AC-3.2.1 Given 有效借出 101 无后续依赖且恢复合规，When 预览 101，Then `can_undo=true`、阻断为空、返回版本与 `as_of`，Loan 仍 ACTIVE。
- AC-3.2.2 Given 同学生归还 110 后借 115、120，另一学生借 121，When 预览 110，Then `can_undo=false` 且阻断为 `[120,115]`，含类型与共享学生资源，不含 121。
- AC-3.2.3 Given 同册依次破损归还 201、修复 205、借出 209 且时间相同，When 分别预览 201、205，Then 阻断为 `[209,205]`、`[209]`，共享资源含该册，按编号降序。
- AC-3.2.4 Given 209 已被 210 撤销，When 预览 205、209、210，Then 205 可撤销，209/210 不入阻断且均不可再撤销。
- AC-3.2.5 Given 无后续依赖但试算导致同册重复在借、学生三册或破损遗失册在借，When 预览，Then 阻断为空、`can_undo=false`、页面无提交控件，业务字段与版本不变。
- AC-3.2.6 Given 有效会话、未登录、已退出、失效会话，When 访问预览页面与查询入口，Then 有效查询不改变资料/版本/操作/撤销记录/收据；无效会话读不到目标、版本或依赖。

## Implementation Notes

- 合同对象字段：`as_of`、`today`、`operation_id`、`kind`、`occurred_at`、`schema_version`、`copy_id`、`student_id`、`loan_id`、`can_undo`、`cannot_undo_code`、`cannot_undo_message`、`blocking_operations`（每项含 `operation_id`、`kind`、`occurred_at`、`shared_resources`）、`violations`（每项 `code`+`message`）、`undo_record`、`versions`（`COPY:`/`STUDENT:`/`LOAN:` 当前版本）、`resources`（被引用资料的只读展示字段）。
- 原因码：`BLOCKED`、`VIOLATES_RULES`、`ALREADY_UNDONE`、`UNDO_NOT_REVERSIBLE`、`NOT_UNDOABLE_KIND`、`UNSUPPORTED_SCHEMA`（`schema_version != 1`），以及本实现补充的 `UNSUPPORTED_SNAPSHOT`（快照缺失或无法解析，无法按快照试算）。`can_undo=true` 时 `cannot_undo_code` 为 null。
- 判定顺序：UNDO → 非撤销类型 → 已撤销 → 快照版本 → 快照完整性 → 阻断 → 试算；阻断优先于试算，二者互斥。
- 试算违规码：`COPY_ALREADY_ON_LOAN`、`STUDENT_LIMIT_REACHED`、`COPY_UNAVAILABLE`、`COPY_ON_LOAN`、`LOAN_MISSING`；失效检查另见下方第二轮评审注记。Story 3.4 新增建档撤销的 `EFFECTIVE_REFERENCE`：仍有未撤销的借阅引用（含已归还、遗失）时拒绝撤销建档。`BORROW`（转 VOIDED 释放额度）与 `RENEW`（恢复到期与次数）不涉及复用在借，恒不违规。
- 两册上限复用 `students/policies.py` 的新常量 `ACTIVE_LOAN_LIMIT`（值仍为 2，仅提取口径，不改写策略行为）；册况按当前 `BookCopy.condition` 判定，因为恢复判定只允许依据操作快照与资源关联，而册况不在本故事的快照契约内。
  - 后续取代：上一句是 3.2 冻结时口径，已由 3.3 的 Spec Change Log ②取代；当前按目标 `before_fields` 的册况快照试算，字段缺失时才取当前册况。
- 页面与接口均拒绝任何额外/重复查询参数（400）；页面未登录跳转登录，接口未登录 401；未知编号 404 且不返回编号、资料或版本。
- 唯一快照版本常量 `SNAPSHOT_VERSION = 1` 位于 `history/undo.py`；后续 3.3 提交侧可复用该读取口径，但不得把预览结果当作授权。
- 第二轮评审（下表 `blind-*`/`edge-*`/`verification-*`）修正：`shared_resources` 按 TEAM-CONTRACT 改回 `COPY:n`/`STUDENT:n` 版本键；试算新增 `COPY_INACTIVE`/`STUDENT_INACTIVE`（失效资料不可恢复在借或破损）；阻断页与不可试算页不再声明"恢复后仍满足"；补充时区标注、借阅编号与阻断页链接；补齐 resources/undo_record/互斥/失效/合同键五类断言。交付口径以本轮为准。

## Spec Change Log

- 2026-12-12 文档同步：补记 3.3 对册况试算的取代、3.4 对建档撤销的扩展及 `EFFECTIVE_REFERENCE`；不修改原冻结意图，不新增实现或测试结果。

## Review Triage Log

| 来源 | 判定 | 证据与处置 |
| --- | --- | --- |
| blind-1 | false | RENEW 缺资源守卫：续借命令固定写 COPY/STUDENT 资源（loans/commands.py Renew 的 Mutation.resources），无资源形态程序不可达，且 RENEW 属 LOAN_KINDS 已校验 loan_id。 |
| blind-2 | false | 试算未查借阅当前状态：RETURN 目标借阅若已 ACTIVE 只可能是该归还被撤销，而该情形先命中 ALREADY_UNDONE，重复计数路径不可达。 |
| blind-3 | medium | 失效册/学生仍被判可撤销，违背 TEAM-CONTRACT 失效资料边界；试算加入 COPY_INACTIVE/STUDENT_INACTIVE 与修复的失效校验，patch。 |
| blind-4 | false | today 未参与判定：AD-5 与史诗上下文明确允许恢复已逾期借阅，逾期不构成阻断。 |
| blind-5 | low | 空 violations 时页面在 BLOCKED/已撤销分支仍称"恢复后仍满足"；改为可撤销才声明、否则示"未执行恢复试算"，patch。 |
| blind-6 | low | as_of 与 occurred_at 裸列两个时区；已标注（北京时间）/（UTC），patch。 |
| blind-7 | low | 阻断项无链接：阻断编号改为指向其预览页，便于逐笔排查，patch。 |
| blind-8 | low | 原因码进界面：码为合同标识且同时给出中文消息，错误页只显消息与 3.1 历史页一致，不处置。 |
| blind-9 | low | loan_id 未展示：页面补"借阅 #N"，patch。 |
| blind-10 | low | 预览链接无条件且返回丢筛选：非可撤销类型点入即得中文原因，非死路；带查询串返回需新增上下文，超出最小修正，不处置。 |
| blind-11 | low | 文案重复与"两册"硬编码：REASONS 与违规消息改用 ACTIVE_LOAN_LIMIT 插值，patch；模板提示句保留。 |
| blind-12 | low | 无界 IN 列表：单次预览涉及的操作量远低于 SQLite 999 参数；补索引需迁移越界，不处置。 |
| blind-13 | false | 阻断含建档类：AD-5 规定共享任一资源的后续有效操作均阻断，建档撤销属 3.4，当前保守阻断符合决策。 |
| blind-14 | low | 快照解析异常被吞：归一为 UNSUPPORTED_SNAPSHOT 并给中文原因，结论不变；加日志需改边界层，不处置。 |
| blind-15 | medium | shared_resources 返回对象且偏离 TEAM-CONTRACT 的版本键格式；改为 `COPY:n`/`STUDENT:n` 并补合同断言，patch。新增字段为 AC 所需，合同未回写属文档范围。 |
| edge-1 | low | 空 violations 文案与 blind-5 同根，合并修复。 |
| edge-2 | medium | 失效资料判定与 blind-3 同根，合并修复。 |
| edge-3 | low | 借阅仅按 pk 试算：快照与资源关联由 commands 同事务写入，不一致状态不可达；加过滤即新增守卫，不处置。 |
| edge-4 | false | login_required 在 require_GET 外：与 3.1 及既有页面同序（认证优先）；已登录非 GET 返回 405，匿名得登录跳转是项目一致行为。 |
| edge-5 | low | SNAPSHOT_VERSION 与 core 硬编码并存：core 固定写 1、预览读 1；共享常量需改核心边界，超出最小修正，不处置，已记入 Notes。 |
| verification-1 | medium | resources 结构与资料标签零断言；补 resources 投影断言与"实体册 001 星空（完好）/学生 一班 007 林"页面断言，patch。 |
| verification-2 | medium | undo_record 四字段与已撤销页未验证；补字段断言及 ALREADY_UNDONE 页"被 #N 撤销/录错/未执行恢复试算"断言，patch。 |
| verification-3 | medium | BLOCKED 与 violations 互斥无用例；新增"同册后续借出且该册已在借"样例，断言 BLOCKED 且 violations 为空、页面不声明满足规则，patch。 |

## Design Notes

可撤销类型限 `BORROW/RENEW/RETURN/MARK_LOST/REPAIR`；`REGISTER_COPY/REGISTER_STUDENT` 返回 `NOT_UNDOABLE_KIND`（属 3.4），`UNDO` 返回 `UNDO_NOT_REVERSIBLE`，已撤销目标返回 `ALREADY_UNDONE`。阻断优先于试算：有阻断时不再报违规，避免两条原因互相掩盖。

后续扩展：上一段的类型限制是本故事冻结时的边界；3.4 已将两类 `REGISTER_*` 纳入预览与逐笔撤销，并检查有效借阅引用。`UNDO` 仍不可撤销，阻断仍优先于试算。

试算按快照 `before_fields`：`BORROW` → 借阅转 VOIDED、释放册与学生；`RENEW` → 恢复原到期与次数；`RETURN/MARK_LOST` → 恢复 ACTIVE、清结束字段；`REPAIR` → 册恢复 DAMAGED。三类不变量：恢复 ACTIVE 时同册无其他 ACTIVE、该学生 ACTIVE 数 ≤2、册况为 GOOD；恢复 DAMAGED 时该册无 ACTIVE 借阅。

后续取代：上述恢复与试算的册况以 3.3 的目标快照口径为准；`REPAIR` 在现实现中通过 `_restored_condition` 优先读取 `before_fields`，而非无条件写死 DAMAGED。

## Verification

**Commands:**
- `.venv/Scripts/python.exe manage.py test history` -- 新增与既有用例通过
- `.venv/Scripts/python.exe manage.py test` -- 全量回归通过
- `.venv/Scripts/python.exe manage.py check` 与 `makemigrations --check --dry-run` -- 无问题、无未生成迁移

**Manual checks:**
- 登录后从历史条目进入预览，分别查看可撤销、依赖阻断、试算违规三种页面；确认无提交按钮、阻断编号降序且含共享资源。
