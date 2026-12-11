---
title: 'Story 1.3 登记并查询实体册'
type: 'feature'
created: '2026-12-11'
status: 'review'
baseline_commit: '61f421db16e6a525643611cfba26407603b4cdc4'
route: 'dispatch'
review_loop_iteration: 0
story_key: '1-3-登记并查询实体册'
planning_baseline: '61f421db16e6a525643611cfba26407603b4cdc4'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/story-1-3-contract-notes.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

登录管理员逐册登记册号、书名、作者，按册号或书名查询，并看到册况及可借原因。完成AC-1.3.1～7，接入1.2的显式操作者。

## Boundaries & Constraints

范围仅1.3及必需公共核心，沿用既定栈和execute/query；页面不直接ORM写业务，无后台CRUD。不实现学生、借还、撤销、重登、统计，不预建其表。人工验收前保持review。

default短IMMEDIATE、timeout=5；read同文件DEFERRED且query_only，仅default迁移。状态/版本/审计/资源/收据同事务，写锁后取一次时间。UTC存储、北京时间显示，严格JSON存TextField。

用户选择A：保留1.3=X、1.4=Y，先冻结候选无关公共核心，再隔离开展，披露既有探索局限。用户已确认由本人同日、同电脑、同模型配置先X后Y，并为Y使用隔离新聊天；具体模型界面名/版本未提供，不冒充已核验。本轮不实现Y。

## I/O & Edge-Case Matrix

| 场景 | 输入/状态 | 预期 |
| --- | --- | --- |
| 登记 | 三字段有效、有效操作者 | trim且保留前导零；GOOD、有效、version=1；恰一操作及收据，303跳受保护收据 |
| 重复/无效 | 同册号；空白或超64/200/100字符 | 重复409 INVALID_INPUT，格式400字段错误，无部分写入；同名异号允许 |
| 查询 | 册号精确、书名子串、AND筛选 | 合同copies封套，id降序，20/100分页，同响应明细和总数同快照；未知字段400 |
| 册况 | GOOD/DAMAGED/LOST/失效夹具 | 原因顺序及返回键依合同；失效排除；无Loan时current_loan_id=null |
| 权限 | 匿名、退出、失效会话、缺身份/CSRF | HTML跳登录、AUTH_REQUIRED/OPERATOR_REQUIRED或403，无泄露/写入 |
| 重试 | 同账号同UUID | 同内容返回原收据；异内容409 IDEMPOTENCY_CONFLICT；失败不换号重试 |
| 并发/故障 | 不同UUID抢同册；收据前失败 | 临时文件库独立连接恰一成功、一重复冲突；四表全回滚；持锁超时503 BUSY |

</frozen-after-approval>

## Code Map

- `accounts/operator_context.py`、`clock.py`、`forms.py`：复用快照、时刻及选择字段。
- `accounts/migrations/0001_initial.py`：已验收，仅Operator；后续迁移增量添加。
- `config/settings.py`、`config/urls.py`：已有default，无read或业务入口。
- `accounts/tests/test_auth.py`：新/copies入口将替代旧404断言，仍验证匿名拒绝。
- `story-1-3-contract-notes.md`：数据、协议和阶段边界；`experiment-A-isolation-check.md`：隔离证据与条件。

## Tasks & Acceptance

- [ ] `library_core/{models,serialization,errors,commands,queries}.py`、`migrations/0001_initial.py`：共享审计/资源/收据及事务/幂等边界；只用测试策略验证候选无关核心。
- [ ] `library_core/{apps,db,routers}.py`、`config/settings.py`：同文件read、query_only及禁止read迁移；配置不破坏已有登录库。
- [ ] `experiment-A-isolation-check.md`：若选A，公共基础验证后单独冻结全长提交，保存同基线隔离方案；未记录实验控制条件前不开始X。
- [ ] `catalog/{apps,models,commands,queries}.py`、`migrations/0001_initial.py`：BookCopy与REGISTER_COPY、copies投影；无未来业务命令。
- [ ] `catalog/{forms,views,urls}.py`、`templates/catalog/{copies,receipt}.html`、`config/urls.py`、`templates/accounts/home.html`：GET/POST /copies、GET /requests/:request_id、导航及身份字段、错误/重试反馈。
- [ ] `library_core/tests/`、`catalog/tests/`、`accounts/tests/test_auth.py`：矩阵、锁内身份和快照、收据重放、故障、只读快照、文件库独立连接并发及1.1/1.2回归。
- [ ] `README.md`、`story-1-3-verification.md`、`sprint-status.yaml`：真实命令、逐AC结果、手动步骤、B/C接缝；仅测过内容可勾选，人工前不done。

AC采用Given/When/Then：

- Given有效身份和资料，When登记，Then新册、操作者快照及收据匹配（.1）。
- Given同号或同名异号，When登记，Then前者拒绝、后者独立（.2）。
- Given空白/超长，When提交，Then字段错误且无副作用（.3）。
- Given匹配册况夹具，When筛选，Then返回匹配册和正确可借原因（.4）。
- Given独立双连接同册号，When同步提交，Then恰一次成功（.5）。
- Given权限不足或同号异内容，When请求，Then拒绝且无新增（.6）。
- Given收据前故障，When回滚，Then册、版本、操作、资源、收据无部分变化（.7）。

## Implementation Notes

执行分阶段：本次首轮实现交接仅完成候选无关library_core、read配置、测试和中立运行说明，完成后返回父流程核验并冻结提交，暂不创建catalog或册特有代码。父流程确认冻结后再交接同一实现代理完成X。不得由子代理提交或自行跳过冻结点。

公共准备已完成：父代理独立复跑62项通过（32.940s），代码核查无catalog/BookCopy/Student/产品策略。公共基线已冻结为f4906e3fd254cb6996d46130a8d8fa1c236ee093，中立允许清单快照另存忽略目录。现在进入第二阶段：同一实现代理可以创建catalog并完成X剩余任务，不实现Y，不自行提交；真实用户数据不用于测试。后续如需修改公共核心，须向父代理明确报告，保留干预证据和两组基线影响。

## Spec Change Log

## Review Triage Log

## Verification

已执行依赖/系统/迁移漂移检查及完整91项测试（50.713s）通过，含临时文件库双连接并发、回滚、只读快照、BUSY及真实HTTP重启；真实1.2库副本迁移通过，未改变源库。证据见story-1-3-verification.md与story-1-3-test-output.txt。公共核心无修改。父流程三路评审与用户人工验收待执行，保持review。启动沿用`manage.py runserver 127.0.0.1:8000 --noreload`。
