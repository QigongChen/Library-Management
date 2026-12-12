# Story 2.3 验证与人工交接

新增首页“查询借阅与办理续借”入口：列表可筛选、分页，确认页展示学生班级学号、册号、原借期、预计新到期日和资格。提交仍由统一execute执行，原到期日加7天、次数为1，LOAN/COPY/STUDENT版本各递增。审计保存实际修改字段前后值及身份时间，收据原号重试不重复续期。

## 自动验收映射

所有下列测试位于`loans/tests/test_renew.py`：

| 条件/矩阵 | 覆盖测试 |
| --- | --- |
| AC1 成功、原借期/数量不变 | test_success_exact_audit_and_idempotency，完整资源行允许差异精确比较 |
| AC2 审计及重放 | test_success_exact_audit_and_idempotency、test_fresh_process_receipt_query_and_original_uuid_replay |
| AC3 已结束/已续/本人及其他逾期、无副作用 | test_domain_order_and_full_rollback，state比较业务、版本、操作、关联、收据完整持久字段 |
| AC4 双连接竞争 | test_two_independent_connections_only_one_renewal；输出RENEW_RACE双响应与最终行 |
| AC5 北京午夜、满额仍允许续借 | test_beijing_midnight_and_full_limit |
| AC6 写入/收据前故障回滚 | test_failure_after_each_write_rolls_back，覆盖Loan、册、学生、Operation、关联、收据写后故障 |
| 文件库锁/提交BUSY、原号重试 | test_file_database_lock_and_commit_busy_retry |
| 格式/身份/失效/版本 | test_payload_identity_versions_and_invalidated_resources |
| 真实HTTP、CSRF、操作者纠正、收据、退出 | test_real_http_csrf_retry_and_logout |
| 列表过滤分页、失效排除、历史册重新借出、长书名、日期极值 | test_records_filters_and_edge_projections |
| 混合学生资格一致性 | test_mixed_students_list_matches_single_renewal_eligibility |

同次完整回归包含原借出、资格、登录、审计核心、迁移与并发测试。新增命令无迁移；配置与迁移漂移检查已通过。

首轮180项发现1项旧失败页测试报错（无resolver_match），已修正。评审补丁后定向27项通过，混合学生专项1项通过。另修正既有借出满额测试最后一步未固定时刻的问题，保留原业务预期。最终完整结果见下方及[原始输出](story-2-3-final-verification.txt)。不将失败轮次记为通过。

三路内置评审完成，逐项处置见[规格](spec-2-3-renew-once.md) Review Triage Log；无延期项。

## 人工步骤（尚未执行）

1. 登录，从首页进入“查询借阅与办理续借”，按册号或学生筛选，验证状态过滤及翻页保留条件。
2. 选择未续借、未逾期且该学生无其他逾期的活动借阅，核对原日期、新日期恰加7天，选择管理员提交。
3. 检查成功收据；返回记录核对同笔借阅仍ACTIVE、次数1、到期日正确。再次打开应说明已续借且禁用按钮；后台伪造重提仍会拒绝。
4. 用有当前逾期或已结束的临时测试记录验证中文原因；到期日当天允许，次日阻断。两册满额但无逾期应可续借。
5. 两窗口打开同笔确认，一边完成后另一边提交须版本冲突，刷新后显示已续借；仅一次延长。
6. 退出后访问列表、确认或POST均应回登录，不泄露资料。结果不确定时查原号收据并沿用原UUID重试。

未修改演示库、未提交推送，人工验收前规格in-review、冲刺review；2.4/2.5仍backlog。

最终独立验证：`manage.py test --verbosity 2` 全部182项通过，162.205秒，无跳过；`manage.py check`、`manage.py makemigrations --check --dry-run`均通过。

## 人工验收结论

2026-12-12（北京时间），用户确认人工验收完毕，Story 2.3已转done。前述待验收说明为交付阶段历史；本轮仅更新记录，沿用既有182项测试及三路评审结果。
