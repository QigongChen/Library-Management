# Story 3.1 验证记录

入口：登录后导航“借阅历史”，页面 `/history`，JSON `/history/query`。

## 验收映射

| AC | 自动验证 |
| --- | --- |
| 3.1.1–2 | test_filters_and_inactive：同名跨班007、册号/书名/组合空集、失效资料 |
| 3.1.3、5 | test_immutable_history_and_undo：原始日期及经办快照、Undo关联、当前Loan恢复15日、撤销行自身重放日期 |
| 3.1.4 | test_end_facts_use_beijing：北京时间跨日、三种结束方式及独立册况备注预期 |
| 3.1.6 | test_pagination_validation、test_replay_across_pages_and_unrelated_resources、test_pagination_links_preserve_filters：20/1分页、空页、非法字段、历史跨页、筛选翻页保留参数 |
| 3.1.7 | test_auth_and_render、test_expired_session、test_error_filters_and_anonymous_priority、test_duplicate_parameters_rejected_after_login：匿名/退出/失效、401优先、登录后重复参数400 |

额外验证：只读查询、只追加和唯一撤销关联、模板转义、错误页不冒充空结果、失效资料标记、中文状态、撤销块渲染、筛选长度边界与其他页面一致。

## 评审

三路评审全部完成，第一轮8条、第二轮18条发现逐项记录在规格Review Triage Log；同根合并修复。无延期发现。第二轮修复：筛选值复用既有字段边界、超出末页区分提示、补齐翻页/重复参数/撤销渲染/撤销重放4项测试。历史重放限定相关COPY并流式读取，但单册自身的历史增长仍增加重放量。

## 环境与边界

未实施2.4–2.5写命令；结束和撤销场景采用隔离模拟数据。不对业务数据库执行迁移，不宣称已人工验收。实际运行历史入口前需在选定验收库执行 `manage.py migrate`，新增 `library_core.0002_undorecord`。

## 人工验收

1. 在验收库迁移后登录，打开“借阅历史”，分别按书名、册号、班级和007筛选。
2. 核对借出/续借日期和经办信息；查看原始审计详情。
3. 使用模拟归还/遗失/撤销数据核对结束方式、备注、曾逾期和撤销关联；当前借阅仍显示当前状态。
4. 翻页、输入非法页码、退出后直接访问页面及JSON入口，核对错误和登录保护。

最终全套结果见 [测试输出](story-3-1-final-verification.txt)。
