# Story 3.3 逐笔撤销借阅和册况操作 — 验证记录

## 交付物

| 文件 | 变化 |
| --- | --- |
| `library_core/commands.py` | `Mutation.after_create(operation, identity)` 钩子；未设置时行为不变 |
| `library_core/tests/test_core.py` | 钩子在校验、调用顺序、不改变既有命令输出三方面的用例 |
| `history/undo.py` | 阻断/试算参数化到任意别名；新增 `evaluate(operation_id, alias, expected_versions)`；试算按快照推导恢复后册况 |
| `history/commands.py`（新） | `UNDO` 策略：输入校验、合同顺序复核、按快照恢复、版本递增、`UndoRecord` 关联 |
| `history/forms.py`（新） | `UndoForm`：原因、目标编号、请求号、版本、经办 |
| `history/apps.py` | 注册 `COMMAND_POLICIES['UNDO']` |
| `history/views.py`、`history/urls.py` | `GET/POST /operations/<id>/undo`；GET 失败回预览页；POST 复用错误页并给刷新入口 |
| `templates/history/undo_confirm.html`（新） | 确认页：结论、当前资料与版本、恢复后果说明、原因与经办表单 |
| `templates/history/undo_preview.html` | 可撤销时给出"填写原因并撤销"链接，预览页仍无提交表单 |
| `loans/views.py`、`templates/loans/error.html` | `failure()` 支持 `editable`/`extra`；错误页渲染"重新预览并刷新版本" |

## AC 映射

| AC | 自动验证 |
| --- | --- |
| 3.3.1 | `test_ac331_payload_rules_and_identity_precede_any_write`、HTTP 组空白原因/缺身份/CSRF/退出用例 |
| 3.3.2 | `test_ac332_undo_borrow_voids_the_loan_releases_the_slot_and_audits`：VOIDED、释放名额、三表各一、原因与经办、版本递增、重启后重放 |
| 3.3.3 | `test_ac333_undo_renew_restores_due_date_and_count_without_touching_slots` |
| 3.3.4 | `test_ac334_undo_return_and_mark_lost_restore_an_overdue_active_loan`：12-16 撤 12-15 到期三笔，恢复在借、逾期 1 天、原备注可查 |
| 3.3.5 | `test_ac335_dependencies_block_and_unwind_one_operation_at_a_time`：`[209,205]` 阻断后逐笔解开 |
| 3.3.6 | `test_ac336_a_preview_never_authorises_a_stale_or_infeasible_write`：旧版本 `STALE_VERSION`、新号命中依赖、额度与册况违规 |
| 3.3.7 | `test_ac337_replay_conflict_already_undone_and_undo_of_undo` |
| 3.3.8 | `test_ac338_two_connections_undo_the_same_renewal_exactly_once` |
| 3.3.9 | `test_ac339_injected_write_faults_roll_back_and_the_same_request_can_retry`（五类 × 撤销关联/收据两个写点）、`test_unknown_schema_and_non_restorable_kinds_never_write` |

额外覆盖：`expected_versions` 缺键/多键均 400（`test_expected_versions_must_cover_exactly_the_target_resources`）、撤销页 BUSY 503、GET 404/400 不落重试死循环、确认页后果说明、预览页链接。

## 评审

三路评审（盲评 16 条 + 边界 3 条 + 验证缺口 3 条）逐条记入规格 Review Triage Log：修复 11 条（违规码兜底、版本键明细、表单字段派生、STALE 刷新入口、GET 失败死循环、后果说明、收据含原因、BORROW 故障注入补齐、核心扩展入合同、三项测试缺口），判定不处置 5 条并给证据。

## 命令

```
.venv/Scripts/python.exe manage.py check            # System check identified no issues
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run   # No changes detected
.venv/Scripts/python.exe manage.py test history     # 64 项通过
.venv/Scripts/python.exe manage.py test             # 297 项通过
```

## 人工验收步骤

1. `migrate`（本故事无新迁移，仍只需 3.1 的 `library_core.0002_undorecord`）。
2. 历史页 → 任一条"撤销预览" → "填写原因并撤销" → 填原因选经办 → 确认。
3. 核对：收据页显示"已撤销操作 #N（类型）：原因"；历史页新增 `UNDO` 条目且原记录快照未变；借阅列表该笔为"已撤销"。
4. 找一笔有后续同册/同学生操作的，确认提交得到"存在依赖"并列出编号，逐笔撤销后可继续。
5. 撤销后回到借阅/首页/逾期，确认名额、逾期笔数、四项统计随之前移。

## 未做（超出本故事）

- 建档撤销与重登（3.4）。
- 撤销预览输出新增"恢复后具体值"（会改 3.2 的查询契约）。
- 各视图重复的 SQLite 忙判定抽公共 helper（会动 2.4/2.5 已验收文件）。
