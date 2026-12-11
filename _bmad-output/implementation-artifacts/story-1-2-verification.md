# Story 1.2 验证记录

实施日期：2026-12-11。状态：实现、自动检查、内置评审及用户人工验收完成；迭代表与规格均为done。规格为 [spec-1-2-explicit-operator.md](spec-1-2-explicit-operator.md)。M1/M2沿用用户已确认通过的记录，不代表三机实测。

## 实现范围

新增Operator及0001迁移、`init_operators --config`、无默认值的实际管理员复用字段、请求身份上下文、不可变身份快照、UTC时钟和固定北京时间转换。没有候选管理页面、业务提交页面/生产替身路由、Operation或收据表。

## 自动检查

| 命令 | 实测结果 |
| --- | --- |
| `.venv\Scripts\python.exe -m pip check` | 通过：No broken requirements found |
| `.venv\Scripts\python.exe manage.py check` | 通过：0 issues |
| `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run` | 通过：No changes detected |
| `.venv\Scripts\python.exe manage.py test accounts --verbosity 2` | 父代理最终复跑43项全部通过，17.325秒，无跳过（新增24项、1.1回归19项，含临时文件空库迁移与真实HTTP重启） |
| `.venv\Scripts\python.exe manage.py test accounts.tests.test_operators.OperatorFileDatabaseTests --verbosity 2` | 1项通过；子进程空库迁移、两次初始化、2人无重复、停用及密码不变 |

迁移生成成功；Django尝试调用环境black时出现非致命WinError5提示。后续迁移一致性检查正常。通用单元测试使用独立测试库；临时文件库测试和1.1真实HTTP重启测试均使用隔离文件库。未改动演示库。

## 逐AC证据

| 验收项 | 实测内容及边界 |
| --- | --- |
| AC-1.2.1 | `InitializeOperatorsTests` 覆盖1～2人初始化、空白规范化、前导零、边界长度、重复配置、冲突旧值、未知字段、空白/超长值、错误JSON/UTF-8、现存加新增最多2人。整批拒绝无部分创建；重试保留停用状态与账号密码。`OperatorFileDatabaseTests` 在真实临时文件空库复核迁移/初始化/重试。 |
| AC-1.2.2 | `OperatorContextTests` 验证真实字段HTML为空选择、候选姓名学号标签、实际CSRF令牌和选择提交；统一execute替身收到request.user和显式ID。不可变快照保留账号ID、操作者姓名学号、服务器UTC aware时刻，固定+08:00跨日显示正确；伪造表单快照字段无效。 |
| AC-1.2.3 | 缺失、空串、格式错误、超大/未知/停用及重复operator_id均返回OPERATOR_REQUIRED且execute未调用、候选库无变更。匿名及注销旧cookie优先AUTH_REQUIRED；缺失/伪造CSRF返回403且无下游调用。快照前停用/删除候选再次拒绝。 |
| AC-1.2.4 | 两个独立Client持相同session cookie，分别提交两名候选，结果各自匹配，session前后完全相同。 |
| AC-1.2.5 | 测试专用URL及execute替身验证合同签名`execute(command_name, payload, context)`，第三参数直接传OperatorContext并断言其中四字段；显式确认生产URL中不存在该路由。没有真实Operation、成功收据或业务审计落库，因此不声称已完成1.3集成。 |

测试数据全部为模拟管理员。单元测试不推断多机或真实业务并发行为。

## 人工验收步骤（待执行）

1. 按README保存模拟UTF-8 JSON，执行迁移和初始化，确认首次新增2人、同配置重试新增0人；登录账号密码仍有效。
2. 将第二人的学号改为第一人学号，或加入未知字段，重试应整批拒绝，原资料不变；恢复原配置重试仍新增0人。
3. 运行README的两个隔离测试模块，核对字段实际渲染/提交、同会话双窗口、拒绝路径、伪造字段、UTC/+08:00、CSRF及注销测试输出；无生产业务提交页面可供点击。
4. B在1.3集成真实业务表单后，重新人工核对每次显式选择、锁内身份复查、同一服务器时刻及业务/Operation/收据原子落库；本故事替身测试不替代这一步。

## B / C 调用顺序

A/C：每个业务POST带CSRF和`operator_id` → `build_operator_context`先鉴权后校验身份 → 将OperatorContext直接传入`execute(command_name, payload, context)`第三参数。不得读取/写入session当前操作者。

B：execute鉴权 → default IMMEDIATE事务获写锁 → `server_now()`取一次时刻 → `snapshot_identity(context, server_time=instant)`复查有效候选并冻结值 → 1.3中与业务、Operation和收据同事务保存。展示用`beijing_time`；不要从POST接收快照账号、姓名学号或时间。

## 内置评审与最终检查

三个独立评审视角均已完成：缺陷、边界场景、验证遗漏。加上父代理差异审计，共10条发现逐项记录于规格的Review Triage Log。已修正配置BOM/孤立Unicode码点、快照建立前重新查询有效账号，以及合同参数、完整错误/字段渲染和追加第二候选的验证遗漏。父代理发现的execute关键字签名偏差已恢复为合同三参数，之后才进入三路评审。

修正后两个相关模块24项通过（1.870秒）；父代理最终全套43项通过（17.325秒），pip check、Django check、makemigrations检查及差异检查通过。先前37项通过为修正前的阶段记录，不作为最终结果。

两项低影响意见未增加复杂机制：标准字段输出规范ID，服务守卫会安全拒绝空白/Unicode数字等篡改值；普通TestCase不证明新写锁获取，本故事也未声称真实业务锁/并发验收。1.3集成真实execute时须重新验证锁内取时、身份复查、原子审计落库。无未解决的中高影响缺陷，无新增延期缺陷记录。

演示库尚未执行本故事迁移或候选初始化，未修改已有登录账号密码；人工按上述命令显式操作。登录首页暂时没有管理员选择控件，这是已批准的复用字段/测试替身范围，实际业务表单在1.3接入。人工验收尚未执行。

## 后续人工验收确认

用户先回报第4步专项测试全部OK，随后明确确认“Story 1.2 人工验收通过”。据此将规格与迭代表从in-review/review转为done。此前缺失的模拟配置文件已补齐；初始化重试、非法配置拒绝和原登录凭据仍有效的人工确认以用户本次验收声明为依据，不补造逐项终端日志。

本次仅更新验收和状态文档，未修改代码、未重跑测试或改动运行数据库。Story 1.3保持backlog，真实业务事务和审计落库的后续联调边界不变。
