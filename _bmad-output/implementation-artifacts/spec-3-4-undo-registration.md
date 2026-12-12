---
title: '3.4 撤销错误建档并重新登记同一对象'
type: 'feature'
created: '2026-12-12'
status: 'in-review'
baseline_commit: 'bd4db9797a86de459e54ddac4c280802308651f1'
route: 'dispatch'
review_loop_iteration: 0
story_key: '3-4-撤销错误建档并重新登记同一对象'
context: ['_bmad-output/implementation-artifacts/epic-3-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** 3.3 已能撤销借还和册况，但 `REGISTER_COPY`/`REGISTER_STUDENT` 仍被判为“不在逐笔撤销范围内”。册号打错、书名或姓名写错时，错误资料会永久有效、永久占用业务键，普通列表里也无法纠正。

**Approach:** 把两类建档纳入逐笔撤销：无有效借阅引用时把原资料置为失效，保留原 ID、唯一键、原快照与历史。新增受保护的 `registration_preview`，按业务键精确取回含失效资料的原 ID、旧字段与当前版本；`REGISTER_COPY`/`REGISTER_STUDENT` 在收到“同一对象”声明与原资源版本时，于原行上重新生效并更正非键字段，追加一条新 `REGISTER_*` 操作。

## Boundaries & Constraints

**Always:** 建档撤销只在“无有效引用”时允许——有效引用指任何 `status != VOIDED` 的借阅；有引用按 AD-5 逐笔阻断，先撤借阅再来。撤销只写 `is_effective=false`，不删行、不改业务键、不改原操作与其快照；版本递增。重登必须同时具备 `same_entity_ack=true` 与原 `COPY`/`STUDENT` 版本，只能改 `title`/`author` 或 `name`，业务键不变，旧 ID 不得分配给其他业务键。失效资料仅在 `history` 与 `registration_preview` 可见。错误码只用 TEAM-CONTRACT 已有枚举，不新增。

**Never:** 不撤销 `UNDO` 本身；不做永久删除；不做批量或级联撤销；不新增迁移（`is_effective` 已存在）；不改 2.4/2.5 已验收的归还/修复行为；不为重登另建借阅入口（误撤借出只回归 2.1 的现有借出入口）；不操作演示库。

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- |
| 撤销建档（无引用） | `REGISTER_COPY` 后尚无借阅 | 恢复后 `is_effective=false`，原 ID/册号保留，普通列表移除，历史仍显示原资料、原因与经办 | N/A |
| 撤销建档（有引用） | 建档后 `BORROW` 仍有效 | 预览 `BLOCKED`；提交 409 `DEPENDENCY_EXISTS` 并给出阻断编号，资料不变 | 先逐笔撤借阅 |
| 撤销重登 | 重登成功后再撤销该 `REGISTER_COPY` | 资料回失效，`title`/`author` 回重登前值（快照），版本再 +1，仅新增一条 `UNDO` | N/A |
| 预览 | 新键 / 有效资料 / 失效无引用 / 失效有引用 | `existing_id=null,versions={},can_reregister=false` / 原记录但 `false` / `true` 且返回原 ID 与版本 / `false` | 非法 `resource_type`、缺键、重复参数 → 400 |
| 重登 | 失效册原 ID=12，`same_entity_ack=true` + 当前版本 | 原 ID 12 生效，册号仍只一行；新增 `REGISTER_COPY` 含声明、旧作者与新作者；收据 303 | N/A |
| 重登拒绝 | 缺声明/声明为假、旧版本、有效资料、提交时有引用 | 400 `INVALID_INPUT`（字段 `same_entity_ack`）、409 `STALE_VERSION`、409 `INVALID_INPUT`、409 `DEPENDENCY_EXISTS` | 均无成功收据、无第二行 |
| 并发 | 两独立连接持同一失效版本、不同请求号 | 恰一次重新生效，另一端 `STALE_VERSION`/`BUSY`；同号原样重发返回原收据 | 只一行、一次有效重登 |
| 鉴权与故障 | 未登录读预览/提交；写点注入 | 401/跳登录，读不到失效资料；操作、版本、撤销关系与收据全部回滚 | `OPERATOR_REQUIRED` 无写入 |

</frozen-after-approval>

## Code Map

- `catalog/validation.py`、`students/policies.py`：`registration(payload)` 唯一字段边界，现只接受三个业务字段；需允许可选 `same_entity_ack`（布尔，HTML 由视图转换），字段限值与去空白口径不改。
- `catalog/commands.py`、`students/policies.py` 的 `RegisterCopy`/`RegisterStudent`：现只支持新建，`expected_versions` 非空即 400；重登分支加在这里，复用同一 `execute` 事务。
- `library_core/commands.py`：`execute` 固定顺序（收据 → 策略 → Operation → 资源行 → `after_create` → 收据），`input` 保存原始 payload，故声明自动入快照。
- `loans/models.py`：`Loan.Status` 含 `VOIDED`；有效引用 = 非 `VOIDED`。
- `history/undo.py`：`UNDOABLE_KINDS`、`_shape_code`、`_violations`、`_restore` 是 3.3 的判定与恢复入口；本故事扩到两类建档，`evaluate` 的读写别名与判定顺序不动。
- `history/commands.py`：`VIOLATION_ERRORS` 映射表与 `KIND_LABELS`。
- `history/views.py`：`KIND_LABELS`、`RESTORE_NOTES`、`resource_label`（失效资料需要可见标记）。
- `catalog/views.py`、`students/views.py`：`_post_*` 的 allowed 字段集、`build_operator_context`、`versions_object` 解析；`catalog/retry.html` 的字段清单。
- `catalog/queries.py`、`catalog/apps.py`：查询策略注册位置；`text_field`/`positive_page` 复用。
- `templates/catalog/copies.html`、`templates/students/students.html`：表单与错误渲染风格；`templates/base.html` 导航。

## Tasks & Acceptance

**Execution:**
- [ ] `loans/references.py`（新）— `effective_references(copy_id=…, student_id=…, alias=…)`：非 `VOIDED` 借阅是否存在 — 建档撤销、重登、预览三处共用同一口径。
- [ ] `catalog/validation.py`、`students/policies.py` — `registration()` 接受可选 `same_entity_ack`（非布尔 → 400 `field_errors.same_entity_ack`），其余键仍拒绝 — 保持单一字段边界。
- [ ] `catalog/commands.py`、`students/policies.py` — `Register*` 增加重登分支：键形态 → 声明 → 存在性 → 业务键一致 → 版本 → 仍有效 → 有效引用；通过后原行更新非键字段并 `is_effective=true`、版本 +1，`before/after_fields` 只记变化字段 — 审计可回退。
- [ ] `catalog/registrations.py`（新）、`catalog/apps.py` — `registration_preview` 查询：按 `resource_type` + 业务键精确查含失效记录，返回合同七字段；`can_reregister` 还要求无有效引用 — 受保护只读入口。
- [ ] `catalog/views.py`、`students/views.py` — `_post_*` 允许并转换 `same_entity_ack`（仅字符串 `true` → `True`，缺省不传，其他值 400）；BUSY 重试字段保留 — HTML 适配器。
- [ ] `catalog/views.py`、`catalog/urls.py`、`templates/catalog/registrations.html`、`templates/base.html` — 页面 `/registrations` 与接口 `/registrations/preview`；页面按新键/有效/失效可重登/失效有引用四种结论渲染，可重登时用既有表单 POST 到 `/copies`/`/students`，含 `same_entity_ack` 勾选与隐藏版本 — 唯一纠错入口。
- [ ] `history/undo.py` — 两类建档加入可撤销集合与快照形态校验；试算检查有效引用（违规码 `EFFECTIVE_REFERENCE`）；恢复写 `is_effective=false` 与快照中的旧字段 — 复用 3.3 事务与判定顺序。
- [ ] `history/commands.py`、`history/views.py` — 新违规码映射 409 `DEPENDENCY_EXISTS`；`KIND_LABELS`/`RESTORE_NOTES` 补建档；`resource_label` 标注“已失效” — 预览与确认页可读。
- [ ] 测试 — `catalog/tests/test_registration_correction.py`（预览、重登、拒绝、并发、故障注入、HTTP 与鉴权）、`history/tests/test_registration_undo.py`（建档撤销、重登撤销、误撤借出后重借 AC-3.4.8）；改 `history/tests/test_undo_preview.py` 与 `test_undo_command.py` 中“建档不可撤销/不在逐笔撤销范围内”的旧断言 — 覆盖全部 AC。

**Acceptance Criteria:**
- AC-3.4.1 无引用建档撤销 → 失效且保留原 ID/唯一键/历史原因与经办；有引用 → 409 且资料不变。
- AC-3.4.2 预览四种结论符合合同；新键 `versions={}` 且引导首次登记；有效资料不给重登。
- AC-3.4.3 原 ID 12 重登 → 仍一行、新 `REGISTER_COPY` 带声明与新旧作者、303 收据；再撤销该重登 → 失效且恢复旧作者，版本继续 +1。
- AC-3.4.4 一班 `007` 重登改姓名 → 仅原 ID 生效，班级学号不变，二班 `007` 不受影响，原姓名在历史可查。
- AC-3.4.5 缺声明/假声明 400、旧版本 409 `STALE_VERSION`、有效引用 409；均无成功收据、无复用 ID 的新行。
- AC-3.4.6 两连接同版本不同号 → 恰一次生效，另一端冲突或 `BUSY`；同号重发返回原收据，业务键只有一行。
- AC-3.4.7 无效会话读不到失效资料且不能提交；缺身份 `OPERATOR_REQUIRED`；写点故障整体回滚。
- AC-3.4.8 误撤借出后在 `2026-12-11` 重新借出 → 按当日重判资格、`2026-12-25` 到期、回填日期被拒、原借阅仍 `VOIDED`。

## Implementation Notes

- **有效引用的唯一定义**：`loans/references.effective_references()` 以“存在 `status != VOIDED` 的借阅”为准，建档撤销、重登和预览三处共用；已归还/遗失仍算引用（它们对应的归还/遗失操作本身就是后续有效操作，AD-5 要求先逐笔撤销），所以提示文案明确写“含已归还、遗失”。`/registrations` 页面、预览与重登错误消息同口径。
- **重登只改非键字段**：复制册只改 `title`/`author`，学生只改 `name`；`copy_code`、`class_name`、`student_no`、`condition` 一律不动；`before_fields`/`after_fields` 只记录发生变化字段，撤销重登因此是普通的快照回退。
- **判定顺序（写命令）**：版本键形态 → 声明 → 行存在 → 业务键一致 → 版本值 → 仍有效 → 有效引用 → 写入；声明先于存在性，保证“只剩声明缺失”时稳定返回 400 而不是 404。
- **HTML 声明适配**：`same_entity_ack` 不是 Django 表单字段；视图只把字符串 `'true'` 转成布尔 `True`，缺省不传，其他值 400。字段错误页与 BUSY 重试页都保留该声明，避免改正后重提退化。
- **撤销恢复**：两类建档复用 3.3 的 `_restore`，额外把 `title/author` 或 `name` 从 `before_fields` 取回；首次建档 `before_fields` 为空，只翻 `is_effective`。试算新增 `EFFECTIVE_REFERENCE`（映射 409 `DEPENDENCY_EXISTS`）作为最后一道不变量守卫。
- **入口**：`/registrations` 页面 + `/registrations/preview` JSON，无参数时只渲染查询表单；重登表单直接 POST 到既有 `/copies`、`/students`，不新增写接口。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 证据与处置 |
| --- | --- | --- |
| blind-1 | medium | 表单字段错误分支只传 `form`，`same_entity_ack` 隐藏域消失，改正后重提会被判“首次登记”；两个视图补传 `acknowledgement`，并加“改字段后 303”的用例。 |
| blind-2 | low | 预览无旧键时传 `referenced=True`，语义错误但被 `bool(record)` 掩盖；改为 `False`。 |
| blind-3 | false | 试算违规不带 `blocking_operation_ids`：真实引用必先由 `BLOCKED` 命中，`EFFECTIVE_REFERENCE` 只是针对“有借阅行却没有操作”这一不可由命令产生的状态的守卫（用例正是直接建的 Loan），无操作编号可给。 |
| blind-4 | medium | 已归还/遗失也算引用，但文案只写“未撤销的借阅”；三处提示改为“未撤销的借阅（含已归还、遗失）”，并加 `RETURNED` 引用用例与 `effective_references()` 无参 `ValueError` 用例。 |
| blind-5 | false | 撤完重登再撤原始建档会写一条无字段变化的 UNDO：与 3.3 已裁定的“无字段变化仍是有效撤销登记”一致（见 3.3 Triage edge-2），且不级联是 AD-5 的明确口径；不另加守卫。 |
| blind-6 | low | 版本键解析在 catalog/students 各一份：两处消息不同，抽公共 helper 需要新增跨应用依赖或扩核心面，收益不抵风险；保留重复。 |
| blind-7 | low | `/registrations` 结果区缺查询时刻；补 `as_of`（UTC）一行，与其它列表页同口径。 |
| blind-8 | false | 页面请求号每次 GET 重新生成、页脚却写“沿用此号重试”：与 `/copies`、`/students` 既有表单完全同形，请求号属于本次渲染的提交，不是可跨刷新的会话标识。 |
| blind-9 | low | 测试名与内容不符；改名 `test_missing_or_duplicate_filters_are_rejected`。 |
| blind-10 | low | `live = …; del live` 死代码；删掉赋值。 |
| blind-11 | medium | `resource_label` 的“（已失效）”与两条 `RESTORE_NOTES` 无断言；新增确认页用例：归档目标含“（已失效）”、有效目标不含。 |
| blind-12 | low | `test_new_registration_requires_empty_versions` 名不副实（现在 400 是缺声明）；改名并断言 `field_errors == ['same_entity_ack']`，学生侧同补。 |
| blind-13 | false | README 未加 Story 3.4：3.1–3.3 均未更新 README，故事级入口说明在 2.5 之后已停，单独补 3.4 反而不一致；能力清单由冲刺状态与验证记录承载。 |
| blind-14 | low | 三连空行与 `isinstance(before, dict)` 不可达分支；已删。 |
| blind-15 | false | `/registrations/preview` 对 POST 返回 405 HTML：`/history/query` 等只读端点同为 `require_GET` 的框架 405，属项目一致行为。 |
| edge-1 | medium | 与 blind-1 同根（声明丢失），合并修复。 |
| edge-2 | false | 非法声明值被回显但不给勾选框：只有篡改请求才可能发出非 `true` 值，正常页面只发 `true`；该分支保持 400，用户回 `/registrations` 重来。 |
| verification-1 | medium | 学生重登撤销只测了首次建档：补 `test_ac343…student…`，断言姓名回旧值、版本 2→3→4、`after_fields` 含 `name`。 |
| verification-2 | medium | 字段错误后声明丢失无人钉住（删掉修复仍全绿）；补 400 页含 `value="true"` 且改正后 303 的用例。 |
| verification-3 | medium | “（已失效）”标记两个方向都无断言；除页面用例外，有效目标断言不含该后缀。 |
| verification-4 | medium | BUSY 重试页是否带声明无覆盖；patch `catalog.views.execute` 返回 `BUSY`，断言 503 页含 `value="true"` 与原请求号。 |
| verification-5 | low | 与 blind-12 同根，合并修复。 |

## Design Notes

重登不是“新建一条同键资料”，是在原行上重新生效：`copy_code`/`class_name+student_no` 是历史唯一键，复用旧 ID 才能让历史重放和“同一本书/同一名学生”的声明对得上。撤销重登因此也不需要特例——它就是一个普通 `REGISTER_*` 操作，按 `before_fields` 回退即可，这正是 3.3 恢复口径的直接复用。

## Verification

**Commands:**
- `.venv/Scripts/python.exe manage.py test catalog students history` — 新增用例与既有用例全部通过
- `.venv/Scripts/python.exe manage.py test` — 全量回归通过
- `.venv/Scripts/python.exe manage.py check` 与 `makemigrations --check --dry-run` — 无问题、无未生成迁移
