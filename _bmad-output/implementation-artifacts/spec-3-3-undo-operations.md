---
title: '3.3 逐笔撤销借阅和册况操作'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: 'c1da7d6324cea5a599f648946f5814fb6e5a067d'
route: 'dispatch'
review_loop_iteration: 0
story_key: '3-3-逐笔撤销借阅和册况操作'
context: ['_bmad-output/implementation-artifacts/epic-3-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** 3.2 只能告诉管理员"这一笔能不能撤"，却没有任何提交入口；错误借出、错选册、误续借、错登记归还/遗失/修复都还留在库里持续影响额度、逾期和册况。

**Approach:** 新增 `UNDO` 写命令（`POST /operations/:id/undo`）：在同一个 IMMEDIATE 写事务里重新求后续依赖、重做恢复试算，通过后把目标操作在业务字段上的效果按不可变快照回退，写一条 `UNDO` 操作、一条 `UndoRecord` 和一张收据。目标操作本身、其快照、原收据永不修改，版本只递增不回退。

## Boundaries & Constraints

**Always:** 每次提交重新在写事务内求依赖与试算，不缓存 3.2 预览结论。只回退目标实际修改过的业务字段，取 `before_fields` 快照，不回填借出日期、不复活已撤销操作、不自动级联。恢复后必验三类不变量（同册唯一在借、学生两册上限、破损/遗失册不可在借）。`UNDO` 自身不可撤销；同一目标只允许一条 `UndoRecord`。审计三表只追加；失败整体回滚，原请求号可重试；收据同号同内容返回原结果，异内容冲突。

**Never:** 不实现 3.4 建档撤销（`REGISTER_COPY`/`REGISTER_STUDENT` 仍返回不可撤销）；不改写既有 `Operation`/`RequestReceipt`/`Loan` 历史行；不新增模型迁移（`VOIDED` 状态与 `UndoRecord` 已在 0001/0002）；不做批量撤销、不做级联；不操作演示库。

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- |
| 输入与身份 | 空白原因、1001 字原因、缺身份、无效 CSRF、退出后提交 | 前两例 400 并指字段 `reason`；缺身份 `OPERATOR_REQUIRED`；CSRF 403；退出跳登录 | 均无写入 |
| 撤借出 | 无依赖的 `BORROW` | 303 到收据；Loan→`VOIDED`，释放名额；新增 `UNDO`+`UndoRecord`+收据，保留原因与经办 | N/A |
| 撤销续借 | `due_on 12-22`、`renew_count 1` | 恢复 12-15、次数 0，在借数不变；可再续借按办理日重判 | N/A |
| 撤销结束类 | 12-15 到期，完好/破损/遗失各一笔，12-16 撤销 | 恢复 `ACTIVE`、清结束字段、重占名额、逾期 1 天并阻断新借与续借；原备注/遗失仍可查 | N/A |
| 依赖阻断 | 201 破损归还→205 修复→209 借出 | 撤 201 得 409 `DEPENDENCY_EXISTS`、`[209,205]`、无写入；依次撤 209/205/201 成功 | 200 逐笔，不自动级联 |
| 版本与规则 | 预览可撤但提交前该生借满两册；或同册已被再借 | 旧版本 409 `STALE_VERSION`；新请求号重提得 409 依赖或册况/额度拒绝 | 原归还仍有效 |
| 幂等与重放 | 成功但响应丢失；同号改原因；新号重复撤；撤 `UNDO` | 原样重发返回原收据；改内容 `IDEMPOTENCY_CONFLICT`；重复撤 `ALREADY_UNDONE`；撤 `UNDO` 409 拒绝 | 无新增业务效果 |
| 并发 | 两连接持同一版本、不同请求号 | 恰一次成功；另一端 `STALE_VERSION`/`ALREADY_UNDONE`/`BUSY` | 仅一条撤销关系与一张收据 |

</frozen-after-approval>

## 后续验收与扩展（2026-12-12 同步）

依据 [冲刺记录](sprint-status.yaml)中已留存的“Story 3.3 人工验收通过”，同步本规格为 `done`，不重新认定验收或重跑测试。上方 Never 中“建档仍不可撤销”仅为 3.3 冻结时的范围；3.4 已实现 `REGISTER_COPY/REGISTER_STUDENT` 建档撤销和同对象重登，当前系统应按 [3.4 规格](spec-3-4-undo-registration.md)及共享合同判断。原冻结段和原评审记录保留。

## Code Map

- `library_core/commands.py`：`execute` 的 IMMEDIATE 事务、收据优先、`Mutation` 契约；本故事需新增一个通用"操作建好后追加关联行"的钩子（见 Implementation Notes）。
- `library_core/models.py`：`Operation`（kind/schema_version/before/after_fields）、`OperationResource`（UNDO 复用目标资源集合）、`UndoRecord`（target/undo 各自 OneToOne，`reason` 1000）。
- `history/undo.py`：3.2 已实现阻断求法与试算违规；本故事把它参数化到 `default` 别名复用，**不改预览输出契约**。
- `history/apps.py`：`QUERY_POLICIES` 注册处，新增 `COMMAND_POLICIES['UNDO']`。
- `loans/commands.py`、`loans/models.py`：各命令写下的 `before_fields` 键与字段形态是恢复的唯一依据；`Loan.Status.VOIDED` 已存在且 `ended_at` 可为空。
- `loans/views.py`、`loans/forms.py`、`templates/loans/error.html`：`confirm_operation` 的 GET/POST、`build_operator_context`、失败页与原请求恢复风格。
- `history/views.py`、`history/urls.py`、`templates/history/undo_preview.html`：预览页与入口；确认页从预览页链接进入，历史列表不直达（避免绕过依赖提示）。
- `students/policies.py`：`ACTIVE_LOAN_LIMIT`（复用口径，不改写策略）。

## Tasks & Acceptance

**Execution:**
- [ ] `library_core/commands.py`：`Mutation` 增加可选 `after_create`（`callable(operation, identity)`），在 `Operation` 与资源行写入后、收据写入前调用；不传时行为不变。补核心层单测证明不改变既有命令输出。
- [ ] `history/undo.py`：把阻断/试算内部函数参数化为 `alias`，预览仍用 `read`；新增 `evaluate(target_id, alias)` 供写命令在同一事务内复用（判定顺序与 3.2 一致）。
- [ ] `history/commands.py`（新）：`Undo` 策略——校验 `{target_operation_id, reason}`、按合同顺序（存在性→版本→依赖→试算）复核、按快照回退业务字段、递增版本、返回 `Mutation` 并在 `after_create` 写 `UndoRecord`。
- [ ] `history/apps.py`：注册 `COMMAND_POLICIES['UNDO']`。
- [ ] `history/views.py`、`history/urls.py`：`GET/POST /operations/<int:operation_id>/undo`——GET 用 `undo_preview` 快照渲染原因表单（不可撤销时不渲染表单）；POST 走 `build_operator_context` + `execute('UNDO', …)`，成功 303 到收据，失败按既有 `failure()` 保留原请求号与输入。
- [ ] `templates/history/undo_confirm.html`、`templates/history/undo_preview.html`：确认页（原因、经办、隐藏版本与请求号）；预览页在可撤销时给出"填写原因并撤销"入口。
- [ ] `history/tests/test_undo_command.py`：用真实 `BORROW/RENEW/RETURN/MARK_LOST/REPAIR` 构造链路，覆盖下列 AC 与矩阵，含 HTTP 鉴权/CSRF、双连接竞态、写点故障注入与重启后重放。

**Acceptance Criteria:**
- AC-3.3.1 空原因/1001 字 → 400 `INVALID_INPUT`；缺身份 `OPERATOR_REQUIRED`；坏 CSRF 403；退出后提交跳登录；全部无写入。
- AC-3.3.2 撤无依赖借出 → 303；Loan `VOIDED`、释放名额；新增 `UNDO`、`UndoRecord`、收据各一，原因/经办/姓名学号/时间齐全；版本递增；重启后原记录与撤销记录可查。
- AC-3.3.3 撤销续借 → `due_on` 回 12-15、`renew_count` 回 0，在借数不变。
- AC-3.3.4 12-16 撤销 12-15 到期且已完好/破损/遗失的三笔 → 均回 `ACTIVE`、清结束字段、占名额、逾期 1 天并阻断新借与续借；原破损备注/遗失仍可查。
- AC-3.3.5 201/205/209 链 → 撤 201 得 409 `DEPENDENCY_EXISTS` 与 `[209,205]`；依次撤 209/205/201 均成功，中间状态合法，无级联。
- AC-3.3.6 预览后该生借满两册 → 旧版本 409 `STALE_VERSION`；新请求号再提交被拒（依赖或册况/额度），原归还仍有效。
- AC-3.3.7 响应丢失重放 → 原样重发得原收据；同号改原因 `IDEMPOTENCY_CONFLICT`；新号重复撤 `ALREADY_UNDONE`；撤 `UNDO` 被拒。
- AC-3.3.8 双连接同步撤销同一续借 → 恰一次成功，另一端版本冲突/已撤销/`BUSY`；一条撤销关系、一张成功收据，两端到期与次数一致。
- AC-3.3.9 五类各一例注入写点/提交前故障及未知 schema → 均整体回滚，版本/操作/资源/撤销/收据不变；此前成功的独立撤销仍有效。

## Implementation Notes

- **路由**：按 TEAM-CONTRACT 用 `POST /operations/<id>/undo`；同名 GET 作为确认页（同视图分派），不复用 `/history/...` 前缀，避免与 3.2 只读入口混淆。
- **核心钩子**：`UndoRecord.undo_operation` 必须指向 `execute` 建出的 `Operation`，而策略在 `Operation` 创建前返回，故 `Mutation.after_create` 是唯一能在同一事务内、同一行写入后补关联行的位置；这是共享核心的最小改动，需在 TEAM-CONTRACT 记一笔。
- **命令 payload**：`{target_operation_id: int, reason: str}`；`reason` 去首尾空白后 1–1000 字符、禁 NUL，空或超长 → `INVALID_INPUT` 且 `field_errors.reason`；原样空白参与摘要，故同号改空白形式即内容不同。
- **版本集合**：`expected_versions` 必须恰好 `{COPY:n}` / `{COPY:n, STUDENT:n}` / 含 `LOAN:n`（目标涉及借阅时）。键集合不符 → `INVALID_INPUT`；值不符 → `STALE_VERSION`。集合以写事务内当前目标资源为准，不信任页面。
- **错误映射（不新增枚举）**：`ALREADY_UNDONE`、`DEPENDENCY_EXISTS`、`STALE_VERSION`、`COPY_UNAVAILABLE`、`LIMIT_REACHED` 直接用合同码（409）；试算违规按 `COPY_ALREADY_ON_LOAN`/`COPY_ON_LOAN`/`COPY_UNAVAILABLE` → `COPY_UNAVAILABLE`，`STUDENT_LIMIT_REACHED` → `LIMIT_REACHED`，`COPY_INACTIVE`/`STUDENT_INACTIVE`/`LOAN_MISSING` → `NOT_FOUND`（404）；`UNDO` 自身、非本故事类型、未知 schema/快照 → 400 `INVALID_INPUT` 并在消息中说明，避免扩充合同错误码。
- **恢复口径（按目标 `before_fields`）**：`BORROW` → `Loan.status='VOIDED'`（`ended_at` 保持空）；`RENEW` → `due_on`/`renew_count` 取快照；`RETURN`/`MARK_LOST` → `status='ACTIVE'`、`ended_at=None`、`return_condition`/`damage_note` 取快照或清空，册况取快照 `COPY:{id}` 的 `condition`（缺失则不动）；`REPAIR` → 册况恢复 `DAMAGED`。UNDO 操作自身快照写回退前/后值（`LOAN:`/`COPY:` 键），供 3.1 历史重放。
- **版本递增**：目标资源 `COPY`/`STUDENT` 各 +1，涉及借阅时 `LOAN` 再 +1，回退字段不回退版本号。
- **资源与结果**：`Mutation.resources` 复用目标的 `COPY`/`STUDENT` 集合（UNDO 不作为后续依赖节点）；`affected_ids` 填恢复到的借阅与册/学生；`message` 说明撤销了哪一笔。
- **幂等**：同一 `UndoRecord` 由 `execute` 先查收据，故原样重发不进入策略；新请求号再撤同一目标在策略内先查 `UndoRecord` 命中 → `ALREADY_UNDONE`，OneToOne 约束作为兜底。
- **落地细节**：确认页 `templates/history/undo_confirm.html` 复用预览页的 `preview_context`（资料、版本、阻断、已撤销块），另加原因表单、经办选择、隐藏请求号与版本，以及 `RESTORE_NOTES` 的后果说明；`POST` 失败复用 `loans.views.failure` 的错误页（保留原请求号与输入），`STALE_VERSION`/`DEPENDENCY_EXISTS` 额外给预览页链接。`history` 应用由此复用 `loans` 的视图辅助函数，属只读复用、无循环导入。

## Spec Change Log

- 2026-12-12 文档同步：按已有人工验收记录将遗漏的规格状态从 in-review 改为 done，并补充 3.4 的范围扩展注记；不改写原开发时序。

- 2026-12-12 实现期修正（经评审确认，不改冻结意图）：①判定顺序明确为「目标身份与快照形态（未知/UNDO/非可撤类型/已撤销/未知 schema）→ 资源存在性 → 版本 → 依赖 → 试算」，`ALREADY_UNDONE` 先于版本校验，避免重放时被版本冲突盖住真实状态；②试算的"恢复后册况"改按目标 `before_fields` 的 `COPY:{id}` 快照推导（缺失时取当前册况），因为 `RETURN`/`MARK_LOST` 的恢复本身就会写回该册况——3.2 曾按"当前册况"判定并记入其 Notes，该口径由本故事取代；③确认页只渲染表单于 `can_undo` 时，不可撤销沿用预览页；④写错误页对 `STALE_VERSION`/`DEPENDENCY_EXISTS` 追加"重新预览并刷新版本"入口，因为原样重发旧隐藏版本必然再次失败。

## Review Triage Log

| 来源 | 判定 | 证据与处置 |
| --- | --- | --- |
| blind-1 | low | `evaluate` docstring 与实现顺序不一致：实现为"形态→存在性→版本→依赖→试算"，已改写 docstring 说明 `ALREADY_UNDONE` 先于版本的理由，并记入 Spec Change Log。 |
| blind-2 | low | 版本键集合不符只报笼统消息：`_check_versions` 现列出"缺少/多余"的具体键，配合新用例断言。 |
| blind-3 | medium | `VIOLATION_ERRORS[...]` 硬索引，新增违规码即 500；改 `.get(…, ('COPY_UNAVAILABLE', 409))` 兜底。 |
| blind-4 | false | `post_undo` 两次 `build_operator_context` 与 `loans.confirm_operation` 完全同形（先快速失败身份、再取表单解析值），属既有项目模式，不重复改。 |
| blind-5 | medium | `UNDO_FIELDS` 手抄字段名，表单加字段即误判"字段未知"；改为 `{'csrfmiddlewaretoken', *UndoForm.base_fields}`，与 loans 侧同法。 |
| blind-6 | medium | 撤销遇 `STALE_VERSION` 只给"原样重试"，旧隐藏版本必然再失败；`failure()` 增加 `extra` 注入点，错误页在 `refresh_url` 存在时给出"重新预览并刷新版本"，并补断言。 |
| blind-7 | medium | 撤销页 GET 失败落到写错误页的"重试本次查询"，对 `/operations/999999/undo` 或 `?x=1` 成死循环；GET 失败改渲染预览页（与 3.2 同形），并补 404/400 用例断言不出现重试链接与表单。 |
| blind-8 | medium | 确认页只有当前资料与版本，看不到后果；`RESTORE_NOTES` 按类型给出静态后果说明（动态日期需扩预览契约，属 3.2 输出范围，未做），并断言页面出现。 |
| blind-9 | false | 历史列表未加"撤销"直链：spec 的 Code Map 已把入口定为预览页→确认页，直连确认页会绕过依赖提示；Code Map 描述随之收敛。 |
| blind-10 | low | 收据 message 不含原因：改为"已撤销操作 #N（类型）：原因（超 100 字截断）"，AC-3.3.2 的现场凭证因此自足；同步更新两条既有断言。 |
| blind-11 | low | `_restore` 重查行而非复用 `evaluation`，且 `Evaluation.after` 未被使用：同一事务内重查是读己之写，无 TOCTOU；`after` 保留作判定输入文档，不做重构。 |
| blind-12 | medium | AC-3.3.9 的借出故障注入被 `if kind == 'BORROW': continue` 跳过（该目标已被独立撤销用完）；另建一笔借出覆盖 BORROW，重试循环五类齐全。 |
| blind-13 | low | `id(connection.connection)` 判两条连接不可靠：并发用例的实质断言是"恰一次成功 + 一条撤销关系"，连接身份仅用于分支说明，保留。 |
| blind-14 | low | 预览页测试名仍称"无提交控件"而页面已加链接：改名 `test_page_and_api_render_without_submit_form`，断言（无 form/button/csrf）不变仍成立。 |
| blind-15 | medium | 共享核心扩展未入合同、Spec Change Log 与 Triage Log 空缺：TEAM-CONTRACT 已补 `Mutation.after_create` 段落，本表与 Change Log 补齐。 |
| blind-16 | low | 各视图重复 `except DatabaseError` 忙判定（全仓第 5 处）：抽出公共 helper 会动 2.4/2.5 已验收文件，收益不抵回归风险，记入后续技术债。 |
| edge-1 | medium | 与 blind-3 同根（违规码索引），合并修复。 |
| edge-2 | false | "恢复后无字段变化仍写 UNDO"：这是有意义的撤销登记（如该册已因其他路径恢复原状），拒绝反而让管理员无法作废该操作记录；快照为空不影响审计可读性。 |
| edge-3 | medium | 与 blind-6 同根（旧版本重试），合并修复。 |
| verification-1 | medium | `expected_versions` 子集被静默接受无人钉住（删除集合校验后 61 项仍全绿）；新增用例断言缺 LOAN 键与多余键均 400 且 `field_errors['expected_versions']`、无撤销记录。 |
| verification-2 | medium | 失败页动作名与返回链接无断言（删掉映射仍全绿）；`STALE_VERSION` 用例补"撤销未完成""重新预览并刷新版本""不含独立的新借出"。 |
| verification-3 | medium | `except DatabaseError` 的 BUSY 分支从未被执行（插入 `raise AssertionError` 仍全绿）；新增 BUSY 用例断言 503、可重试文案、请求号保留、状态不变。 |

## Design Notes

撤销不是"重放反向命令"：它不调用 RETURN/REPAIR 等领域策略（那些会按当前日期和资格重新判定），而是直接按快照回退字段，因此撤销一笔 12-15 到期的归还会得到"逾期 1 天的在借"，而不是"今天归还"。这正是 AC-3.3.4 期望的结果，也是 AD-5 允许恢复逾期借阅的原因。

## Verification

**Commands:**
- `.venv/Scripts/python.exe manage.py test history` -- 新增撤销命令用例与既有预览用例通过
- `.venv/Scripts/python.exe manage.py test` -- 全量回归通过
- `.venv/Scripts/python.exe manage.py check` 与 `makemigrations --check --dry-run` -- 无问题、无未生成迁移

**Manual checks:**
- 登录后从历史条目进入预览 →"填写原因并撤销"→ 提交，核对收据页、历史页新 `UNDO` 条目与原记录快照未变。
