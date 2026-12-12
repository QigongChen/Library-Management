---
title: '3.1 查询图书与学生的借阅历史'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: '22a0f4c545f3a3cb7e2508394326132bbce67144'
route: 'dispatch'
review_loop_iteration: 0
story_key: '3-1-查询图书与学生的借阅历史'
context: ['{project-root}/_bmad-output/project-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent
补齐历史查询，按图书或学生核对原始借阅、续借和结束记录，区分历史事实与当前状态。提供只读页面及history查询，显示撤销关联；不等待2.4–2.5写功能完成。

## Boundaries & Constraints
始终经query读取同一read快照，服务端北京时间，保留前导零和失效资料历史；原操作不可修改。合同字段及分页保持一致。仅新增UndoRecord模型和迁移支持正式撤销关联，在隔离测试库验证，不对业务库执行迁移。禁止实现撤销命令及2.4–2.5功能，保留他人改动。

## I/O & Edge-Case Matrix
| 输入 | 行为 |
| --- | --- |
| 多项筛选 | AND组合；册号/班级/学号精确，书名/姓名包含；空字符串忽略 |
| 未知字段或非法分页 | 400；默认20、最大100 |
| 空集或超出末页 | items为空、total准确 |
| 失效资料或已撤销操作 | 保留历史及原快照，当前值另行标明 |
</frozen-after-approval>

## Code Map
- `library_core/queries.py`：统一认证、read事务、一次时间及物化边界。
- `library_core/models.py`：Operation、OperationResource、AppendOnlyModel；缺UndoRecord。
- `loans/queries.py`：现有loans只展示有效资料及当前逾期，不作为历史投影。
- `loans/commands.py`：LOAN:id字段快照及资源关联；借出/续借快照可复用。
- `config/urls.py`、`templates/base.html`：路由和导航；独立history模块减少与2.4–2.5冲突。

## Tasks & Acceptance
**Execution:**
- [x] `library_core/models.py`、`library_core/migrations/0002_undorecord.py`：新增只追加UndoRecord，target_operation与undo_operation各唯一、PROTECT，原因/账号/操作者快照/时间按合同。
- [x] `history/__init__.py`、`history/apps.py`、`history/queries.py`、`config/settings.py`：注册history策略；资源关联筛选、操作ID降序分页、批量投影原input/before_fields/after_fields及身份、loan_id、is_undone和undo_record；从快照展示当时日期、归还/遗失和曾逾期，不能用当前状态覆盖历史。
- [x] `history/views.py`、`history/urls.py`、`config/urls.py`、`templates/history/records.html`、`templates/base.html`：增加GET历史页面和JSON查询入口，页面登录跳转、接口401，筛选翻页保留参数，展示当前借阅入口与审计详情，模板自动转义。
- [x] `history/tests/test_queries.py`、`history/tests/test_views.py`、`history/tests/test_models.py`：隔离模拟数据覆盖以下AC、矩阵、只读约束和失效资料；不依赖2.4–2.5写命令。

**Acceptance Criteria:**
- AC-3.1.1 Given 两班均有007林同学，When 姓名查询再限定一班007，Then 先返回两人再仅一班，显示班级且保留007。
- AC-3.1.2 Given 星空001/010且二班007只借010，When 书名、001、001加二班007查询，Then 匹配两册、001、空集total=0。
- AC-3.1.3 Given 12月1日借出后续借，When 按loan_id核对记录，Then 显示借出日、原12月15日/新22日到期、每次账号和管理员姓名学号时间，归还为空。
- AC-3.1.4 Given 22日到期次日破损归还及完好归还/遗失样例，When 不同时区查看，Then 结束方式、归还日、备注、曾逾期一致，已结束不计当前逾期。
- AC-3.1.5 Given 模拟续借已撤销，When 查历史及当前借阅，Then 原输入前后日期和操作者仍在、is_undone=true，撤销编号原因时间姓名学号完整，当前到期日恢复15日。
- AC-3.1.6 Given 21条操作且无新提交，When 默认前两页及未知筛选，Then 20/1条、total=21、ID降序无重复；未知字段400。
- AC-3.1.7 Given 未登录/退出/会话失效，When 访问页面及history查询，Then 页面引导登录、查询拒绝且不泄漏业务数据。

## Implementation Notes

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 证据与处置 |
| --- | --- | --- |
| blind-1 | medium | 每页缓存所有较早Operation；限定本页册关联并流式迭代，patch。 |
| blind-2 | low | 错误分支未传filters，输入丢失；直接补传，patch。 |
| blind-3 | medium | 错误分支仍执行empty模板；成功结果增加error分支隔离，patch。 |
| blind-4 | low | is_effective已返回但模板未用；直接显示失效标记，patch。 |
| blind-5 | low | 实际/history/query重复参数先于认证返回400；既有guard前移，patch。 |
| edge-1 | medium | 与blind-1同根，合并修复但独立记录。 |
| edge-2 | low | 与blind-5同根，合并修复但独立记录。 |
| verification-1 | medium | 结束字段测试根据结果自身计算预期，不能检测字段丢失；按固定操作ID分别断言，patch。 |
| r2-blind-1 | false | 筛选白名单缺loan_id等：矩阵只定义册号/班级/学号/书名/姓名，AC-3.1.3按loan_id取自item字段，test_immutable_history_and_undo已断言。 |
| r2-blind-2 | low | 筛选值仅strip、未复用既有长度与类型边界；改为复用catalog/students的text_field（同loans/records口径），patch。 |
| r2-edge-1 | low | 与r2-blind-2同根（超长筛选无400），合并修复并新增页面/接口双向断言。 |
| r2-blind-3 | false | page空串按非法分页400，矩阵只对筛选字段规定忽略空串，分页字段不受此豁免。 |
| r2-blind-4 | low | 缺(resource_type,resource_id)索引、未读schema_version；当前数据量下无可见代价，补索引需新迁移越出本故事边界，不处置。 |
| r2-blind-5 | false | loan_keys[0]取值为插入序（before合并after），非字典序排序；快照只由commands写入单LOAN键与ISO日期，fromisoformat路径无脏数据来源。 |
| r2-blind-6 | false | 缺is_overdue/overdue_days：矩阵要求快照中的归还/遗失与曾逾期，当前逾期由“当前借阅”入口承担。 |
| r2-blind-7 | false | AUTH_REQUIRED分支非死代码：catalog同口径测试证明query可抛该错误，属鉴权竞态兜底；JSON裸码与硬编码标签为契约内呈现。 |
| r2-blind-8 | low | 当前资料为空的分支不可达（每个操作必带COPY与STUDENT且PROTECT防删）；审计详情dict呈现为设计选择；无page_size选择器不在矩阵内，不处置。 |
| r2-blind-9 | false | UndoRecord缺自撤销/kind约束：本变更无撤销写入路径，约束随撤销命令落地；diff中的pycache为本次生成diff的产物，提交时排除。 |
| r2-edge-2 | false | 单个操作快照容纳多LOAN键：commands每操作只写一个LOAN键，程序无法到达。 |
| r2-edge-3 | false | ended_at非ISO/无时区导致500：该值只由代码以带时区ISO写入，无外部写入路径。 |
| r2-edge-4 | low | 超出末页仍显示“无匹配历史”；改为区分total>0的“本页无记录，请返回前页”，patch。 |
| r2-edge-5 | false | 与r2-blind-9同根（UndoRecord约束），合并。 |
| r2-edge-6 | false | 同类型多资源取最后一个：所有操作固定一COPY一STUDENT，同类型重复不可达。 |
| r2-verification-1 | medium | 翻页链接未验证，筛选可静默丢失；新增21条操作后按页面链接取第二页并断言筛选参数，patch。 |
| r2-verification-2 | low | 认证后的重复参数守卫无测试；补登录后页面与接口双400断言，patch。 |
| r2-verification-3 | low | 撤销块渲染无断言；补UndoRecord后页面“已撤销/撤销#编号原因/经办”断言，patch。 |
| r2-verification-4 | medium | 撤销行自身重放状态无断言；补items[0]的kind/before_due_on/due_on断言，patch。 |

## Verification
- `.venv/Scripts/python.exe manage.py test history`：15 项通过，覆盖全部AC、矩阵、只读与失效资料。
- `.venv/Scripts/python.exe manage.py test`：197 项通过（2026-12-12 复跑）。
- `.venv/Scripts/python.exe manage.py check` 与 `makemigrations --check --dry-run`：无问题、无未生成迁移。

