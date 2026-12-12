---
title: 'Story 2.4 归还图书并登记破损修复'
type: 'feature'
created: '2026-12-12'
status: 'draft'
route: 'dispatch'
review_loop_iteration: 0
story_key: '2-4-归还图书并登记破损修复'
context: ['_bmad-output/implementation-artifacts/epic-2-context.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

管理员归还活动借阅，选择完好或破损并记录备注；破损册修复后恢复可借，额度与当前逾期即时重算，原破损及操作历史保留。

## Boundaries & Constraints

沿用execute/query、文件SQLite写锁、服务端单次时刻、版本及幂等收据。归还仅结束ACTIVE，允许逾期学生归还；修复仅有效DAMAGED且无ACTIVE，不能恢复LOST。每次明确选择管理员，所有入口鉴权。只记录实际修改字段前后快照，历史不可改写。不实现遗失或撤销、不改演示库、不提交推送；人工验收前保持review。

## I/O & Edge-Case Matrix

| 场景 | 输入或状态 | 预期 |
| --- | --- | --- |
| 完好归还 | ACTIVE、GOOD | RETURNED、服务端ended_at、return_condition GOOD、册GOOD；三版本+1，额度只释放一次 |
| 破损归还 | ACTIVE、DAMAGED及非空备注 | RETURNED、保存备注、册DAMAGED不可借；三版本+1 |
| 字段错误 | 破损备注空白、状况非法、备注超长 | INVALID_INPUT字段错误，无持久变化 |
| 修复 | 有效DAMAGED无ACTIVE | 册GOOD、COPY版本+1；原Loan备注、审计及学生版本不变，恢复可借 |
| 拒绝 | 已结束归还；GOOD/LOST/有ACTIVE修复 | ALREADY_ENDED或COPY_UNAVAILABLE中文原因，无额外操作 |
| 旧页/身份 | 缺错多版本、失效资料、伪造日期、匿名/退出、缺操作者/CSRF | 按合同顺序拒绝，版本冲突先刷新，资料不泄露 |
| 并发 | 两连接归还同Loan；修复竞争及续借/归还竞争 | 至多一次同类生效；三版本及最终状态一致，额度无重复释放 |
| 重试/故障 | 两命令同号同/异内容、写入及提交故障、锁忙、重启 | 原收据/幂等冲突；失败全回滚，原号可重试；保存双响应与数据库证据 |

</frozen-after-approval>

## Code Map

- `loans/models.py`已含结束、状况、备注及约束，无需新模型；`loans/commands.py`真实所属资源与三版本可复用。
- `library_core/{commands,queries}.py`管理事务、时间、审计和收据；不自开写事务。
- `loans/{queries,forms,views,urls}.py`及`templates/loans/`已有列表、确认、原URL恢复；沿用续借入口模式。
- `catalog/{queries,views,urls}.py`、`templates/catalog/`已有册查询；增加修复确认入口。
- `students/policies.py`与catalog查询从ACTIVE推导额度、逾期、可借，不新增计数器。
- `loans/tests/test_renew.py`提供完整字段比较、故障、文件库竞争和子进程重启模式。

## Tasks & Acceptance

- [ ] `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：先补return_form/repair_form查询、字段及拒绝细则。
- [ ] `loans/commands.py`、`loans/apps.py`：注册RETURN/REPAIR，严格原合同输入；RETURN校验真实LOAN/COPY/STUDENT三版本、REPAIR仅COPY。RETURN修改status/ended_at/return_condition/damage_note及册况；REPAIR仅改册况。分别关联COPY+STUDENT/COPY，原子审计与收据。
- [ ] `loans/queries.py`、`catalog/queries.py`：分别实现return_form/repair_form受保护同快照预览，返回原记录、资格、版本及as_of；列表显示归还时刻、状况、备注，修复后仍可查原破损记录。
- [ ] `loans/{forms,views,urls}.py`、`catalog/{views,urls}.py`、`templates/{loans,catalog}/`：GET/POST /loans/:id/return及/copies/:id/repair；从借阅/册列表进入，显示身份与原状况。破损备注最长1000、去首尾空白后必填，完好归还空备注存null，非空破损备注返回字段错误。成功303收据；失败保留原UUID/版本/地址与输入并允许纠正字段及操作者。
- [ ] `loans/tests/test_return_repair*.py`：矩阵、完整成功允许差异与拒绝无副作用、精确快照、真实HTTP鉴权/CSRF、双连接竞态、各写点/提交故障及重启原号重放，运行既有回归。
- [ ] `_bmad-output/implementation-artifacts/story-2-4-verification.md`、本规格及`sprint-status.yaml`：保存七项AC映射、实际输出与人工步骤，交付review。

Given活动借阅，When完好归还，Then结束并释放额度（AC1）。Given破损及备注，When归还，Then停借且保存备注（AC2）。Given空白破损备注，When提交，Then字段拒绝且不变（AC3）。Given可修复册，When修复，Then恢复可借且原记录仍可查（AC4）。Given不合法状态，When重复归还或修复，Then拒绝无变化（AC5）。Given并发归还，When同步提交，Then恰一次结束（AC6）。Given成功重试或故障，When重放或回滚，Then幂等且原子（AC7）。

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

运行`.venv/Scripts/python.exe manage.py check`、`manage.py makemigrations --check --dry-run`及`manage.py test --verbosity 2`。人工核对完好归还、破损必填、修复恢复、历史备注、重复拒绝与退出保护；未执行不标通过。
