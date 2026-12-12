---
title: 'Story 4.2 验证记录'
story_key: '4-2-核对首页四项统计与库存明细'
created: '2026-12-12'
status: 'review'
---

# Story 4.2 验证记录

本机环境：Python 3.14.8、Django 5.2.20 LTS、SQLite 3.53.1；`manage.py check` 无问题，`makemigrations --check --dry-run` 返回 No changes detected，无模型迁移。

## 专项结果

`manage.py test reports.tests.test_dashboard`：14 项全部通过，5.058 秒，退出码 0，未跳过任何用例。

## 全量结果

`manage.py test`：231 项全部通过，188.633 秒，退出码 0。基线为 4.1 收尾时的 217 项，本故事新增 14 项，两项不复相加。

## 逐条 AC 证据

| AC | 用例 | 断言要点 |
| --- | --- | --- |
| 4.2.1 | `test_empty_or_fully_undone_inventory_reports_zero_with_clock` | 空库四项为 `(0,0,0,0)`；返回键只有 `as_of`/`today`/四项，无 `items`；全部建档撤销且存在 `VOIDED` 借阅时仍为 0；操作与收据计数为 0；首页不出现排名、评价、联系方式及学生姓名。 |
| 4.2.2 | `test_baseline_quadruple_matches_detail_and_excludes_undone_copy` | A～F 共 6 册、可借 A/B、在借 C/D、逾期仅 C；G 不在有效明细内；与 `copies` 查询 `total` 交叉核对为 6；首页 `context.summary` 为 `(6,2,2,1)`，显示北京时间查询时刻与业务日期，`Cache-Control` 含 `no-store`，匿名访问与 POST 均重定向。 |
| 4.2.3 | `test_row_borrow_available_copy`、`test_row_renew_same_day_due_copy`、`test_row_return_overdue_copy_good`、`test_row_return_overdue_copy_damaged`、`test_row_repair_damaged_copy`、`test_row_mark_lost_overdue_copy`、`test_row_register_new_good_copy` | 七行分别用真实 `BORROW`/`RENEW`/`RETURN`/`REPAIR`/`MARK_LOST`/`REGISTER_COPY` 办理，逐行等于样例表 `(6,1,3,1)`/`(6,2,2,1)`/`(6,3,1,0)`/`(6,2,1,0)`/`(6,3,2,1)`/`(6,2,1,0)`/`(7,3,2,1)`，且各产生 1 条操作与 1 张收据；每行按撤销形态恢复后回到 `(6,2,2,1)`。 |
| 4.2.4 | `test_beijing_midnight_and_client_timezones_use_the_server_instant` | 北京 23:59 为 `(6,2,2,1)`，次日 00:00 为 `(6,2,2,2)`；客户端时区 −12/−3/0/+14 结果不变。 |
| 4.2.5 | `test_quadruple_never_mixes_two_states_during_an_independent_commit` | 独立写连接在查询进行中提交 C 的归还，首次响应仍为 `(6,2,2,1)`，提交后新查询为 `(6,3,1,0)`，未出现 `(6,3,2,1)` 一类混排。 |
| 4.2.6 | `test_failed_write_rolls_back_and_invalid_sessions_read_nothing`、`test_refresh_does_not_write_operations_versions_or_receipts`、`test_unknown_filters_and_payloads_are_rejected_without_writes` | 收据落库后注入故障，四项与全表状态不变、C 仍逾期且仍为 `ACTIVE`；未登录、已退出、会话过期、账号停用均不能读取首页或 `dashboard`；重复刷新不新增操作、版本或收据；带筛选字段的 `dashboard` 返回 `INVALID_INPUT`/400。 |

## 实测输出

```
DASHBOARD_READ_SNAPSHOT {"before": [6, 2, 2, 1], "after": [6, 3, 1, 0], "same_file_independent_writer": true, "mixed_states_rejected": true}
Ran 14 tests in 5.058s
OK
Ran 231 tests in 188.633s
OK
```

## 未覆盖与待联调

- 真实 `UNDO` 命令属 E3（3.3），当前分支未实现。4.2.3 的“同日撤销后恢复 `(6,2,2,1)`”以撤销后的夹具形态验证，不冒充真实撤销联调；合并 3.3 后需按真实撤销复验借出、续借、归还、修复、遗失与新增建档六类恢复，并再次与 4.1 名单总笔数交叉核对。
- 首页人工浏览器浏览、演示库未操作；本次未启动服务，未变更 `.local/db.sqlite3`。
