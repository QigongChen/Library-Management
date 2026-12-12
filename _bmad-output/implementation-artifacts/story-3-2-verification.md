# Story 3.2 验证记录

入口：登录后“借阅历史”各条目“撤销预览”链接，页面 `/history/<id>/undo-preview`，JSON `/history/<id>/undo-preview/query`。

## 验收映射

| AC | 自动验证 |
| --- | --- |
| 3.2.1 | test_ac321_valid_borrow_preview_is_read_only：可撤销、阻断为空、版本与 as_of、借阅仍 ACTIVE |
| 3.2.2 | test_ac322_later_student_dependencies_block_in_descending_order：同学生 120/115 阻断、不列 121、共享学生资源 |
| 3.2.3 | test_ac323_same_copy_dependencies_follow_operation_ids：201→[209,205]、205→[209]、共享册键 |
| 3.2.4 | test_ac324_undone_dependency_leaves_no_blocker：已撤销项与 UNDO 不入阻断，205 可撤销，209/210 不可撤销 |
| 3.2.5 | test_ac325_trial_violations_without_blockers、test_inactive_resources_and_missing_loan_are_not_restorable、test_repair_restoration_requires_copy_to_be_free：三类违规与失效/缺借阅，阻断为空且无写入 |
| 3.2.6 | test_authentication_required_for_page_and_api、test_logged_out_and_expired_session_do_not_leak、test_preview_never_writes |

额外验证：合同形状（`shared_resources` 版本键、`resources` 投影）、阻断与试算互斥、已撤销页撤销关联、无提交控件、`Cache-Control` 由 `never_cache`、未知/非正编号 404/400 不泄漏、重复参数 400。

## 评审

三路评审完成，23 条发现逐项记入规格 Triage Log；medium 5 条（失效资料判定、合同形状、resources/undo_record/互斥断言）与 low 8 条中可最小修正者已 patch，其余 false/low 不处置并记录证据。无延期条目。

## 环境与边界

只读预览，未实现 3.3 撤销提交、3.4 建档撤销及 2.4–2.5 写命令；RETURN/MARK_LOST/REPAIR 样例为隔离模拟快照，不依赖队友未合的写路径。无新增迁移，未改动业务数据库。

## 人工验收

1. 登录后从“借阅历史”任一条目点“撤销预览”。
2. 核对“当前资料/当前版本/结论”，确认页面没有提交按钮。
3. 对存在后续共享资源的操作，确认阻断列表按编号降序、显示类型与共享资料，并可从阻断编号继续查看。
4. 对无阻断但恢复会违规的操作，确认显示试算违规且结论为不可撤销；对已撤销操作，确认显示撤销编号、原因、时间与经办。

最终全套结果见 [测试输出](story-3-2-final-verification.txt)。
