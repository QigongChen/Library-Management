# Story 3.4 撤销错误建档并重新登记同一对象 — 验证记录

## 交付物

| 文件 | 变化 |
| --- | --- |
| `loans/references.py`（新） | `effective_references()`：非 `VOIDED` 借阅即有效引用，建档撤销/重登/预览三处共用 |
| `catalog/validation.py`、`students/policies.py` | `registration()` 接受可选布尔 `same_entity_ack`，其余未知键仍拒绝 |
| `catalog/commands.py`、`students/policies.py` | `Register*` 重登分支：键形态→声明→存在→业务键→版本→仍有效→引用；只改非键字段并递增版本 |
| `catalog/registrations.py`（新） | `registration_preview` 查询：按业务键精确取回含失效的原 ID、`existing_record`、版本与 `can_reregister` |
| `catalog/apps.py` | 注册 `QUERY_POLICIES['registration_preview']` |
| `catalog/views.py`、`students/views.py` | `same_entity_ack` HTML 适配（仅 `'true'`）；字段错误页与 BUSY 重试页保留声明 |
| `catalog/views.py`、`catalog/urls.py` | `/registrations` 页面与 `/registrations/preview` JSON |
| `templates/catalog/registrations.html`（新） | 查询、四种结论、原资料与版本、勾选框与重登表单 |
| `templates/base.html` | 导航新增“纠错重登” |
| `history/undo.py` | 两类建档纳入撤销；`EFFECTIVE_REFERENCE` 试算；恢复时置失效并回填旧字段 |
| `history/commands.py`、`history/views.py` | 违规码映射 409 `DEPENDENCY_EXISTS`；建档恢复后果说明；“（已失效）”标记 |

## AC 映射

| AC | 自动验证 |
| --- | --- |
| 3.4.1 | `test_ac341_registration_undo_archives_the_row_and_keeps_its_history`（保留 ID/册号/历史/经办）、`test_ac341_a_live_borrow_blocks_the_registration_undo`（409 且资料不变）、`test_a_live_loan_without_an_operation_is_an_effective_reference` |
| 3.4.2 | `test_copy_preview_reports_new_live_archived_and_referenced`、`test_student_preview_reports_new_live_archived_and_referenced`、`test_preview_validates_every_filter_shape_without_writing` |
| 3.4.3 | `test_reregistration_reactivates_the_original_row_and_audits_the_change`、`test_only_the_changed_fields_enter_the_snapshots`、`test_ac343_undo_of_a_reregistration_restores_the_previous_fields` |
| 3.4.4 | `test_reregistration_keeps_class_and_number_and_leaves_the_other_class_alone`、`test_ac344_student_reregistration_keeps_the_key_and_the_old_name_in_history`、`test_ac343_undo_of_a_student_reregistration_restores_the_previous_name` |
| 3.4.5 | `test_rejections_never_write_and_never_reuse_the_id_for_another_key`、`test_a_still_effective_row_and_a_live_reference_are_both_refused`、`test_first_registration_accepts_absence_and_rejects_the_declaration`、`test_post_rejects_a_missing_or_non_true_declaration_without_writing` |
| 3.4.6 | `test_same_archived_version_different_request_ids_reactivates_exactly_once`、`test_same_request_id_returns_one_receipt_and_one_effective_row`（文件 SQLite、两条真实连接） |
| 3.4.7 | `test_anonymous_invalid_and_expired_sessions_cannot_read_the_archive_or_submit`、`test_post_without_operator_keeps_the_request_and_writes_nothing`、`test_write_point_faults_roll_the_reregistration_back` |
| 3.4.8 | `test_ac348_a_voided_borrow_is_judged_again_on_the_day_it_is_redone`（12-11 重借、12-25 到期、回填被拒、原借阅仍 `VOIDED`） |

额外覆盖：字段错误页保留声明并可改正后 303、BUSY 重试页保留声明与请求号、`effective_references()` 无参 `ValueError`、已归还借阅同样阻断、确认页“（已失效）”标记（有效目标不含）。

## 评审

三路评审（盲评 15 条 + 边界 2 条 + 验证缺口 5 条）逐条记入规格 Review Triage Log：修复 15 条（其中 edge-1 与 blind-1、verification-5 与 blind-12 同根合并），判定不处置 7 条并给证据（试算违规无阻断编号、链式空转撤销、版本键解析重复、请求号刷新、README、POST 405、篡改声明）。

## 命令

```
.venv/Scripts/python.exe manage.py check            # System check identified no issues
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run   # No changes detected
.venv/Scripts/python.exe manage.py test catalog students history      # 168 项通过
.venv/Scripts/python.exe manage.py test             # 329 项通过
```

## 人工验收步骤

1. 登录后从导航进入“纠错重登”，确认无参数时只显示两个查询表单。
2. 在借阅历史里撤一笔没有借阅的图书建档：资料从 `/copies` 消失、历史仍显示原书名/作者与经办；再打开该操作的撤销预览，确认资料标注“（已失效）”。
3. 回到“纠错重登”，按原册号取回：应显示原 ID、旧书名/作者与当前版本，并给出勾选框；勾选“我确认这是同一本实体册”，改正作者后提交，确认 303 到收据、原 ID 生效、`/copies` 只有一行。
4. 在历史里撤销这次重登，确认资料回失效、作者回旧值、版本继续递增（4）。
5. 学生同理：一班 `007` 撤销建档后重登改姓名，确认班级学号不变、二班 `007` 不受影响。
6. 找一笔有过借阅的建档：预览显示“仍有未撤销的借阅引用（含已归还、遗失）”，提交被拒；逐笔撤销借阅后返回本页，出现重登表单。
7. 退出登录后直接访问 `/registrations` 与 `/registrations/preview`，确认分别跳登录与 401，且响应中不含旧资料。

## 未做（超出本故事）

- 撤销 `UNDO` 本身（Q4 已定首版不做，错撤用新业务登记纠正）。
- 重登时修改册号、班级、学号或册况（合同规定业务键与册况不动）。
- 级联撤销与批量撤销（AD-5 要求逐笔）。
- 为 `/registrations` 增加独立写接口（复用既有 `/copies`、`/students`）。
