# Story 2.2 验证与人工交接

实现：共用纯资格解释函数，从各自现有快照的ACTIVE记录推导额度与逾期。选择、确认页显示中文原因和活动到期日；提交拒绝带出锁内到期日。版本、鉴权、事务和原号恢复沿用原入口。

## 自动验收映射

| 条件 | 实际测试 |
| --- | --- |
| AC1 满额明确原因 | test_other_window_fills_limit_old_form_then_fresh_form_refused、test_real_preview_pages_and_expired_identity_hide_dates |
| AC2 逾期及日期 | test_multiple_overdue_preview_and_http_refusal_match_without_writes |
| AC3 到期当天可借 | test_conditions_active_limit_overdue_and_due_today；test_write_core_blocks_after_next_beijing_midnight验证次日拒绝 |
| AC4 旧页面复核 | test_other_window_fills_limit_old_form_then_fresh_form_refused |
| AC5 身份失效不泄露 | test_real_preview_pages_and_expired_identity_hide_dates |
| AC6 拒绝无副作用 | EligibilityTests.state比较册、学生、借阅、Operation、OperationResource、RequestReceipt全部字段；各拒绝用例核对 |
| 结束记录过滤 | test_ended_past_due_loans_do_not_consume_quota_or_current_overdue |
| 日期排序重复 | test_real_projection_and_confirmation_sort_dates_and_keep_duplicates |

命令使用`.venv/Scripts/python.exe`：`manage.py check`通过，`manage.py makemigrations --check --dry-run`无变化。首轮167项因旧学生投影字段集合断言失败；同步新增合同字段后169项完整通过（146.150秒）。评审补充测试后最终结果另见本文件末尾，原始输出见[最终验证](story-2-2-final-verification.txt)。未把首轮失败记为通过。

内置三路评审：blind、edge、verification-gap均完成；完整字段无副作用、次日写核心、排序重复测试已补；结束记录已有真实ORM回归，核实拒绝该重复发现。无延期项。

## 人工验收步骤（尚未执行）

1. 登录，在借出流程选择有两笔未逾期活动借阅的学生，确认选择/确认页显示额度已满及上限两册；提交显示LIMIT_REACHED。
2. 选择有当前逾期的学生，确认页面和提交失败显示OVERDUE_BLOCKED中文原因与每笔相关到期日。
3. 在临时测试数据中确认今天到期不算逾期、尚有额度可借；次日阻断。
4. 两窗口打开同一学生，另一窗口先借满；旧窗口提交须要求刷新，刷新后再提交显示满额。
5. 退出，再访问带学生及册编号的选择/确认URL或提交，须回到登录且无资料泄露。

演示库未迁移或修改，无新增迁移，未提交或推送。人工确认前规格in-review、冲刺review；后续故事保持backlog。

最终独立回归：171项全部通过，141.800秒，无跳过。配置及迁移漂移检查均通过。

## 人工验收结论

2026-12-12（北京时间），用户确认人工验收完成，Story 2.2已转done；前述待验收说明为交付阶段历史。本轮仅更新记录，沿用既有171项测试与三路评审结果。
