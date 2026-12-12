---
title: 'Story 2.3 按规则续借一次'
type: 'feature'
created: '2026-12-12'
status: 'done'
baseline_commit: '86c3434e775e725b20a0a4bad80873adeeabbc62'
route: 'dispatch'
review_loop_iteration: 0
story_key: '2-3-按规则续借一次'
context: ['_bmad-output/implementation-artifacts/epic-2-context.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

管理员选择当前借阅，确认原到期日与预计新到期日，显式声明操作者，安全办理一次续借并取得可追溯收据。

## Boundaries & Constraints

仅ACTIVE、未续借、北京办理日不晚于到期日且学生无任一当前逾期可续。到期日从原值加7天，次数变1，原借出日、状态及在借数量保持。沿用execute/query、锁后单次时刻、版本、幂等、审计及鉴权合同。失败完整回滚，无业务或日志增量。禁止客户端日期，不实施归还、遗失、撤销，不改演示库，不提交推送；人工验收前保持review。

## I/O & Edge-Case Matrix

| 场景 | 输入或状态 | 预期 |
| --- | --- | --- |
| 成功 | 北京2026-12-23、ACTIVE/count0、原到期12-23、无逾期 | 同一借阅到期12-30/count1；LOAN/COPY/STUDENT版本各+1；前后快照、身份、时间、资源关联及收据原子保存 |
| 拒绝 | 已结束、已续、本人或其他ACTIVE逾期 | ALREADY_ENDED、RENEW_NOT_ALLOWED、OVERDUE_BLOCKED及中文原因；无任何持久字段变化 |
| 边界 | 到期日北京最后一刻/次日 | 当天允许，次日逾期拒绝；结束记录不产生当前逾期 |
| 格式/旧页 | 非法ID、额外字段、缺多错版本、失效资料、旧版本 | 按身份、格式、收据、存在、版本、领域顺序拒绝；旧表单不补新版本 |
| 重试 | 同UUID同内容/异内容、响应丢失及重启 | 原收据/幂等冲突；查询收据并原号重试，不重复续期 |
| 竞争 | 文件SQLite双独立连接同时续借 | 至多一次成功，次数1，仅延7天；保存双响应和最终数据证据 |
| 故障 | 状态、版本、操作、关联、收据写入或提交失败 | 全部回滚，原号可重试；锁忙沿用BUSY |
| 身份 | 匿名、退出、失效会话、缺操作者、缺CSRF | 先拒绝，不泄露借阅或资格资料；预览始终只读 |

</frozen-after-approval>

## Code Map

- `loans/models.py`已有日期、次数及版本约束，无需新模型；`commands.py`借出策略、`library_core/commands.py` Mutation提供事务与审计接缝。
- `students/policies.py`已有ACTIVE逾期解释，复用严格日期边界，但满额不阻断续借。
- `loans/{queries,apps}.py`注册只读策略；`library_core/queries.py`管理物化快照。
- `loans/{forms,views,urls}.py`复用身份、版本、错误恢复；`templates/catalog/receipt.html`复用统一收据。
- `loans/tests/test_{borrow,concurrency,migrations}.py`提供真实表单、文件库竞态、故障及重启模式。

## Tasks & Acceptance

- [x] `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：先补续借查询与领域错误细则：领域顺序ALREADY_ENDED→RENEW_NOT_ALLOWED→OVERDUE_BLOCKED，满额不阻断续借。
- [x] `loans/{commands,apps}.py`：注册RENEW，仅loan_id，校验所属三版本；只改due_on/renew_count，三版本递增，审计只记录实际修改字段前后值并关联COPY/STUDENT。
- [x] `loans/queries.py`：新增loans列表及renew_form单笔确认（真实Loan决定所属COPY/STUDENT；正常查询仅有效资料，结束记录可查但不可续），复用合同投影与分页，返回资格、原日期、新日期及三版本；筛选与字段严格校验，一响应一快照。
- [x] `loans/{forms,views,urls}.py`、`templates/loans/`、`templates/accounts/home.html`：增加GET /loans/records受保护列表及GET /loans/:id/renew确认，保留GET /loans原借出三步，POST /loans/:id/renew成功303收据；显示学生班级学号、册号、借期、次数、资格、北京时间及参考提示；恢复表单保留原ID/版本并提交原续借URL。
- [x] `loans/tests/test_renew*.py`：矩阵、完整持久字段对比、精确审计快照、真实HTTP/CSRF、两连接竞争、故障回滚及进程重启重试。
- [x] `_bmad-output/implementation-artifacts/story-2-3-verification.md`、本规格及`sprint-status.yaml`：保存证据与人工步骤，完成后review。

Given符合条件的借阅，When续借，Then同笔加7天（AC1）。Given成功请求，When查审计或重放，Then快照完整且仅一次生效（AC2）。Given任一不合格条件，When提交，Then明确拒绝且无变化（AC3）。Given双连接竞争，When同步续借，Then最多一次成功（AC4）。Given到期日边界，When跨北京午夜办理，Then资格正确（AC5）。Given写入后故障，When回滚，Then全部字段、版本及日志恢复（AC6）。

## Implementation Notes

用户批准后实施RENEW及只读列表/确认，复用现有模型无需迁移。首轮180项发现失败页无路由信息回归，已修正；旧测试另发现日期未全冻结，保持原业务断言补齐时刻。定向27项和混合学生专项通过，最终完整回归运行中。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 核实与处理 |
| --- | --- | --- |
| blind-1 长书名筛选 | medium / patch | 实际登记上限200，新筛选100确会拒绝；已复用原字段校验并补回归。 |
| blind-2 重复查询 | low / patch | 每条重新读取及资格查询造成分页查询放大；局部projector复用批量记录和事实，无新增接口。 |
| blind-3 状态控件 | low / patch | 策略支持而页面无法选择；已加保留值的状态下拉。 |
| blind-4 不合格仍可提交 | low / patch | 页面明确不合格仍有按钮；直接按can_renew禁用，核心复核保留。 |
| blind-5 查询错误标题 | low / patch | 列表错误误称借出失败；已按路由准确显示及返回查询。 |
| blind-6 查询缺测试 | medium / patch | 新增真实登录列表、文字/ID/状态过滤、分页、参数、失效及资格回归。 |
| blind-7 成功字段不变 | medium / patch | 原original未使用，已精确比较完整成功行，仅允许到期/次数/三版本改变。 |
| edge-1 历史册状态 | medium / patch | 已结束记录的册重新借出时原投影误报可借；改为真实ACTIVE册关联并测试。 |
| edge-2 日期溢出 | low / patch | 手工极端日期使整页不可读；局部处理预计新日期为空，列表保持可读并测试。 |
| edge-3 长书名 | medium / patch | 与blind-1同根因，复用字段约束及长书名测试。 |
| gap-1 登录列表无验证 | medium / patch | 与blind-6同根因，补混合状态/失效记录及分页精确ID验证。 |
| 父流程 无路由直接失败页 | medium / patch | 全套旧测试暴露resolver_match=None错误；安全读取路由信息，旧BorrowView测试通过。 |
| 父流程 混合学生事实 | medium / patch | 批量投影曾混用他人逾期；按student_id过滤，新增列表与单笔一致性回归。 |
| 父流程 日期敏感旧测试 | low / patch | 满额判断脱离固定时刻而依赖实际日期，补同一instant冻结，不改业务期待。 |

三路发现逐项核实，均按局部修正处理，无延期项。合同补充发生在首轮实现后，已核对最终实现与合同一致；不宣称先改合同的步骤当时已完成。


## Verification

运行`.venv/Scripts/python.exe manage.py check`、`manage.py makemigrations --check --dry-run`及`manage.py test --verbosity 2`；保存实际输出及矩阵映射。人工核对列表、确认、成功收据、重复续借拒绝与退出保护，未测不标通过。



最终独立验证：182项全套测试通过（162.205秒），无跳过；配置与迁移漂移检查通过。矩阵所有行均有运行通过的测试，证据映射见[交付记录](story-2-3-verification.md)。人工验收尚未执行，保持in-review。未改演示库、未提交或推送。

## 人工验收结论

2026-12-12（北京时间），用户在本聊天确认人工验收完毕，据此将Story 2.3规格与冲刺状态更新为done。E2完成3/5，保持in-progress，2.4/2.5保持backlog。上文待验收表述为交付阶段历史。本次仅同步记录，沿用182项自动测试及三路评审证据，未修改应用代码、操作数据库、重跑测试或提交推送。
