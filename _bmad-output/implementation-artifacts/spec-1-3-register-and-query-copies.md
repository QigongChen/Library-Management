---
title: 'Story 1.3 登记并查询实体册'
type: 'feature'
created: '2026-12-11'
status: 'done'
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

- [x] `library_core/{models,serialization,errors,commands,queries}.py`、`migrations/0001_initial.py`：共享审计/资源/收据及事务/幂等边界；只用测试策略验证候选无关核心。
- [x] `library_core/{apps,db,routers}.py`、`config/settings.py`：同文件read、query_only及禁止read迁移；配置不破坏已有登录库。
- [x] `experiment-A-isolation-check.md`：若选A，公共基础验证后单独冻结全长提交，保存同基线隔离方案；未记录实验控制条件前不开始X。
- [x] `catalog/{apps,models,commands,queries}.py`、`migrations/0001_initial.py`：BookCopy与REGISTER_COPY、copies投影；无未来业务命令。
- [x] `catalog/{forms,views,urls}.py`、`templates/catalog/{copies,receipt}.html`、`config/urls.py`、`templates/accounts/home.html`：GET/POST /copies、GET /requests/:request_id、导航及身份字段、错误/重试反馈。
- [x] `library_core/tests/`、`catalog/tests/`、`accounts/tests/test_auth.py`：矩阵、锁内身份和快照、收据重放、故障、只读快照、文件库独立连接并发及1.1/1.2回归。
- [x] `README.md`、`story-1-3-verification.md`、`sprint-status.yaml`：真实命令、逐AC结果、手动步骤、B/C接缝；仅测过内容可勾选，人工前不done。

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
| 来源 | 判定 | 证据及处置 |
| --- | --- | --- |
| parent-1 北京时间显示 | medium | X预审：Django date过滤器将+08 aware时刻再次转为UTC却标北京时间，违反R06/AD-6；已在catalog格式化字符串并测跨日HTML。 |
| parent-2 晚期认证失效 | medium | X预审：锁内AUTH_REQUIRED原先渲染普通错误，未按HTML约定跳登录；已修GET/POST/收据并回归，关联R02/AD-7。 |
| blind-1 浏览器maxlength | low | HTML约束原始长度，后端约束trim后长度，合法满长加空白会在粘贴时截断；删除不当浏览器截断、保留后端上限并补渲染提交验证，patch。 |
| blind-2 页码格式范围 | low | positive_page整数允许10位范围但字符串限9位；直接统一有界解析及边界断言，patch。 |
| blind-3 POST早期DB错误 | medium | 身份/表单读取不在execute错误边界，锁竞争可能直接500且普通失败表单再次查询候选；补DB-free保号重试及整个POST边界错误转换，patch，关联R04/AD-2。 |
| blind-4 query未知异常 | medium | 注册查询策略RuntimeError未转DomainError；补INTERNAL_ERROR和事务清理测试，公共核心干预P1。 |
| blind-5 服务端输出错误分类 | medium | 策略生成非法JSON时严格序列化抛INVALID_INPUT，使服务端缺陷误归400；将输出协议失败转内部错误且回滚，公共核心干预P1。 |
| blind-6 收据失败重试提示 | low | UUID虽保留在地址栏，错误页未显示或提供同号重试，只有新表单导航；补原号显示与同号GET重试，明确独立新登记，patch。 |
| blind-7 收据缺书目摘要 | low | 收据按合同仅返回CommandResult及内部ID，确实无三字段摘要；成功反馈和后续列表均可用。扩展此摘要需额外服务/协议，非日常明显缺陷且超出直接改正，按low复杂性规则拒绝，不改固定返回结构。 |
| blind-8 提交阶段失败证据 | medium | 原故障均在commit前，不能证明全部插入后commit失败回滚；补独立读者阻塞COMMIT、证明收据插入已发生、四表回滚和原号重试的文件库测试，patch。 |
| blind-9 HTML分页证据 | medium | 直接query分页正确不证明页面链接保留筛选；补跟随实际链接验证，patch。 |
| blind-10 实验记录旧状态 | low | 开头及最后事件仍是准备/13项，尚未归档最新实现与带阶段输入；更新当前状态、原始事件和三次输入来源，不虚构个人时间，文档patch。 |
| edge-1 位置参数upsert | medium | bulk_create只查kwargs，Django允许位置参数update_conflicts绕过限制；显式绑定原签名并测位置/关键字拒绝，公共核心P1，关联R09/AD-4。 |
| gap-1 页面分页链接 | medium | 验证遗漏证据可信：删除next_url不会导致原测试失败；与blind-9同根因，补真实HTML翻页。 |
| gap-2 册况可借标签 | medium | 服务投影断言不覆盖模板分支，反转is_available原HTTP测试仍可通过；补GOOD/DAMAGED/LOST逐行断言，patch。 |

## Verification

最终父流程独立执行依赖/系统/迁移漂移检查及完整101项测试（63.939s）通过，含临时文件库双连接并发、commit失败四表回滚、只读快照、BUSY及真实HTTP重启；真实1.2库副本迁移通过，未改变源库。三路内置评审有效发现已修正并复核，无延期项；低级收据摘要建议拒绝，重复发现合并。证据见story-1-3-verification.md及两份测试输出。

公共核心P1为独立提交339eddbd9e4d0b18c77d0c953f5b947f0eb63107，只改四个中立文件；原基线不改写。修正后的中立zip独立临时目录65项通过（33.471s），干预时序及摘要见experiment-A-run-record.md。Y未执行。用户人工验收尚未执行，遵循用户要求spec保持in-review、sprint保持review，覆盖技能默认自动done。启动沿用`manage.py runserver 127.0.0.1:8000 --noreload`。

## 人工验收结论

2026-12-11（北京时间），用户在本聊天明确确认“Story 1.3 人工验收通过”。据此将本规格及冲刺Story 1.3状态由review更新为done；上文待验收记录为交付阶段历史。此前101项自动测试及内置评审证据保持不变，本次仅更新验收记录，没有改动应用代码或重跑测试。Story 1.4及其他未实施故事保持backlog，实验Y未启动；此确认不代表实验A整体或课程审批通过。
