---
title: 'Story 2.4 归还图书并登记破损修复'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: '22a0f4c545f3a3cb7e2508394326132bbce67144'
route: 'dispatch'
review_loop_iteration: 0
story_key: '2-4-归还图书并登记破损修复'
context: ['_bmad-output/project-context.md']
---

<frozen-after-approval reason="用户已确认 Story 2.4 故事卡并要求开始代码开发">

## Intent

管理员结束在借记录，登记完好或破损。修复后可恢复册况，原归还记录和破损备注继续可查。

## Boundaries & Constraints

按 FR-8/9 和 TEAM-CONTRACT，沿用受保护页面、显式操作者、服务端时钟、版本校验、审计和原请求号收据。当前借阅及可借状态从数据库推导。复用现有表及迁移。范围限归还和修复。

## I/O & Edge-Case Matrix

| 场景 | 输入或状态 | 预期 |
| --- | --- | --- |
| 完好归还 | ACTIVE、GOOD，现有三资源版本 | RETURNED，保存服务端归还时刻，释放一个名额，完好可借 |
| 破损归还 | ACTIVE、DAMAGED 归还选项，非空备注 | 借阅结束，备注去首尾空白后保存，册况 DAMAGED |
| 修复 | 有效破损册无 ACTIVE，仅 COPY 版本 | 册况 GOOD 且可借，保留原归还备注和记录 |
| 拒绝 | 空备注、遗失/非破损/仍在借册、结束借阅、旧版本 | 字段或业务错误，状态及审计不变 |
| 并发与故障 | 双连接同时归还，或事务内写入失败 | 仅一次结束，故障整体回滚 |
| 重试 | 同号同请求或同号不同内容 | 原收据或幂等冲突，无第二次操作 |

</frozen-after-approval>

## Code Map

- `loans/models.py` 已有结束字段及约束。`loans/commands.py` 复用借阅资源加载和版本。`library_core/commands.py` 管理写事务、操作和收据。
- `loans/queries.py` 和 `catalog/queries.py` 提供现有读取投影。使用同一只读快照提供确认数据。
- `loans/forms.py`、`loans/views.py`、`loans/urls.py` 复用登录、身份解析、请求号和失败处理；`templates/loans/` 及 `templates/catalog/copies.html` 提供入口。

## Tasks & Acceptance

- [x] 在 TEAM-CONTRACT 记录归还和修复只读确认及错误规则。
- [x] 在 `loans/commands.py` 注册 RETURN、REPAIR，验证版本及册况，按实际更改记录快照。
- [x] 在 `loans/queries.py` 加入确认查询，在借阅列表展示归还信息，在册查询提供修复入口。
- [x] 通过确认表单提交命令并以 303 跳转收据，错误页保留原请求。
- [x] 在 `loans/tests/test_return_repair.py` 验证状态、投影、身份、收据、竞态和回滚。
- [x] 核对全套回归结果。

Given 一笔逾期在借，When 完好归还，Then 该笔从在借和逾期判断中移除。
Given 破损归还后修复，When 管理员查询实体册和借阅记录，Then 册况恢复可借且原备注继续可查。

## Implementation Notes

复用现有模型及已登记的操作类型，无需迁移。确认页使用 read 快照。两个命令在默认库事务中检查版本。归还递增 LOAN、COPY 和 STUDENT 版本，修复只递增 COPY。确定的备注校验失败允许原号更正，结果不确定时仍沿用原请求内容。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 证据与处理 |
| --- | --- | --- |
| 独立复核 · 列表空筛选 | medium / patch | 浏览器会提交空文本字段，旧等值筛选因此漏掉符合册号的记录。跳过规范化后的空值并用完整筛选请求回归。 |
| 独立复核 · 空字符 | low / patch | `CharField` 拒绝 NUL，但旧命令校验可接受。命令现返回备注字段错误。 |
| 独立复核 · 响应丢失 | medium / patch | 两张确认页显示原请求号及收据链接。 |
| 独立复核 · 操作历史 | 保留至 3.1 展示 | 原归还记录、备注和不可变操作及收据已通过测试。按册或借阅检索完整审计日志属于 3.1。 |
| 独立复核 · 曾逾期 | low / patch | 已归还的记录按北京时间归还日显示已逾期归还，当前逾期仍仅统计在借。 |
| 独立复核 · 确定失败的重试 | low | 共享页面保留原请求恢复，版本冲突等错误已显示具体原因及返回确认入口。 |
| 独立复核 · 首页入口 | low / patch | 链接文案补充归还。 |
| 独立复核 · 修复后外借 | 已验证 | 父流程临时库直接执行 BORROW，修复前为 COPY_UNAVAILABLE，修复后重新借出成功。 |
| 独立复核 · 繁忙重试 | medium / patch | 两个 POST 入口分别模拟 BUSY，读取恢复表单，用原字段提交并核对收据。 |
| 独立复核 · 重启 | 已验证 | 父流程重新启动独立 Python 进程，连接同一临时库并重放两次原申请，验证状态和历史仍在。 |
| 边界审查 · 文件字段 | low / patch | 确认表单拒绝未定义的 multipart 文件字段，HTTP 测试覆盖。 |
| 边界审查 · 操作者并发停用 | low / patch | 普通表单失败保留管理员字段提示，OPERATOR_REQUIRED 仍提供补选。写事务再次验证身份。 |
| 边界审查 · 版本整数上界 | 既有边界 | 极大版本在保存失败后由现有事务回滚。故事未改版本上界或跨命令策略。 |
| 边界审查 · 空字符 | low / patch | 与独立复核同一根因，命令已拒绝。 |
| 边界审查 · 极端时间 | false | 正常归还时刻由时钟服务写入，公开请求不能指定时间。仅格式化已归还记录的结束时刻。 |
| 验证复核 · 可提交按钮 | medium / patch | 检查符合条件时两个页面确实渲染可用按钮。 |
| 验证复核 · 更正表单 | medium / patch | 测试使用错误页面实际渲染的隐藏字段重新提交。 |
| 验证复核 · 繁忙请求 | medium / patch | 读取两个繁忙响应的原号、版本和其他请求字段并提交渲染表单。 |
| 验证复核 · 在借破损册 | low / patch | HTTP 测试断言实体册列表没有修复入口。 |
| 验证复核 · 册状态页面 | medium / patch | 首轮全量回归暴露旧单元格断言失败。修复操作移到独立列并保留原状态单元格，原断言通过。 |

## Verification

Django 配置检查、迁移漂移检查通过。初次交付定向回归 8 项通过，全量回归 189 项通过，用时 182.630 秒。独立进程复查原号收据与破损历史通过。初次交付曾为 `review`；其后隔离 HTTP 验收及上游收尾记录已将规格和冲刺更新为 `done`。逐项证据、人工步骤及后续验收见 [Story 2.4 验证记录](story-2-4-verification.md)。

2026-12-12 本机继续复核，补齐管理员在预检查后被停用时的首次失败补选入口；原号、版本及业务输入保持。实际测试环境和本轮全套/专项结果另见[补齐规格](spec-2-4-operator-recovery.md)，不替代初次交付证据。
