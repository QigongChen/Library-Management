---
title: 'Story 1.1 使用共用账号安全登录与退出'
type: 'feature'
created: '2026-12-11'
status: 'done'
baseline_commit: '8d1c8ed9db2892bbbc5da32bfa19d7b238fcebd6'
route: 'dispatch'
review_loop_iteration: 0
story_key: '1-1-使用共用账号安全登录与退出'
context: ['_bmad-output/project-context.md']
---

<frozen-after-approval reason="人工确认后冻结">

## Intent

建立最小 Django 工程，让管理员通过共用账号安全登录、主动退出。只实施 Story 1.1，覆盖 AC-1.1.1～5。

## Boundaries & Constraints

2026-12-11 用户随后明确确认课程 M1/M2 已通过，并批准本规格、允许实施 Story 1.1。课程状态依据用户声明记录，与 BMAD 规划 PASS 分开。完成实现、测试及内置评审后等待人工验收，人工验收前不得标记 done。

使用 Python 3.14.11、Django 5.2.20、SQLite≥3.31；官方 startproject、服务端模板、数据库会话及 CSRF。依赖只从根 requirements.txt 安装，精确固定传递依赖。配置密钥持久保存在忽略文件中，默认绑定本机，演示 DEBUG=False。

不实施 1.2 的操作者选择、业务模型、execute/query、借还、撤销或统计；首页只显示已登录状态。认证动作不写业务 Operation，不开放 Django 管理后台。

## I/O & Edge-Case Matrix

| 场景 | 输入 | 预期 |
| --- | --- | --- |
| 登录 | GET/POST /login | CSRF 表单；正确凭据进入受保护首页，安全处理 next，禁止跳外站 |
| 拒绝 | 错误、未知、空凭据 | 无认证会话、不回显密码，不披露账号是否存在 |
| 鉴权 | 匿名、过期、退出后的会话 | 页面跳登录；直接调用认证守卫得到 AUTH_REQUIRED，无业务读写 |
| 退出 | POST /logout | 有效令牌使当前会话失效；缺失/伪造令牌403；GET405 |
| 初始化 | 显式交互式命令 | 密码隐藏输入并哈希；重试不重置既有密码；不自动生成业务资料 |
| 重启 | 同库、同密钥 | 未过期会话保持；重放已退出 cookie 不能恢复登录 |

</frozen-after-approval>

## Code Map

- `architecture.md`、`_bmad-output/project-context.md`：栈与安全约束。
- `_bmad-output/planning-artifacts/epics.md`：Story 1.1 五项 AC。
- `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：认证路径及后续接口；不修改其业务语义。
- 仓库目前只有规划材料，无 manage.py、应用或可复用测试。

## Tasks & Acceptance

按依赖顺序实施，以下路径均为拟新增：

- [x] `requirements.txt`、`.gitignore`：统一锁定依赖，忽略密钥、环境、运行库及测试产物。
- [x] `manage.py`、`config/{settings,urls,wsgi,asgi}.py`：官方脚手架、本地绝对路径 SQLite、default 会话、CSRF、模板及安全配置；read 连接等首次业务使用时再引入。
- [x] `accounts/management/commands/init_account.py`：显式幂等初始化共用普通账号，拒绝覆盖既有密码；Operator 留给1.2。
- [x] `accounts/{urls,views,guards}.py`：登录、POST退出、受保护首页及供服务层复用的认证守卫，账号从服务器会话取得。
- [x] `templates/base.html`、`templates/accounts/{login,home}.html`、`static/app.css`：中文本地资源、CSRF退出表单、无虚构统计。
- [x] `accounts/tests/`：覆盖矩阵、CSRF真实校验、无效会话、外站next、初始化重试和文件库跨进程重启；测试库与演示库隔离。
- [x] `README.md`、`_bmad-output/implementation-artifacts/story-1-1-verification.md`：复制可执行命令、实际结果、B/C交接；通过验证和审查后再更新迭代表。

验收：Given 有效账号，When 正确登录，Then 会话关联账号并进入受保护首页（AC-1.1.1）。Given 未登录，When 错误/未知/空凭据，Then 无认证会话且无密码回显（.2）。Given 未登录/退出/失效会话，When 请求页面和直接入口，Then 无泄露或写入（.3）。Given 登录会话，When 各种方法/CSRF退出请求，Then 分别成功失效、403或405（.4）。Given 文件会话库，When 真正停止再启动进程，Then 未过期会话保留、已退出会话仍失效（.5）。未实现的后续业务入口不能声称已测试。

## Implementation Notes

2026-12-11：已按批准范围完成实现，父代理独立复跑14项全部通过（14.425s）。Code Map与Verification原段落保留为规划时记录；当前证据见同目录story-1-1-verification.md。人工验收前保持in-review；本轮内置评审修正正在回归。


## Spec Change Log

## Review Triage Log
| 来源 | 判定 | 证据与处理 |
| --- | --- | --- |
| blind-1 旧门禁现状 | low | 旧环境报告和上下文描述上一阶段，未标历史会误导接手者；补后续授权与当前进展说明，保留原检查事实。 |
| blind-2 规格旧现状 | low | Code Map和Verification描述规划时状态，确有歧义；发现的修复仅编辑规格，按评审规则拒绝作为代码缺陷；在Implementation Notes补实际证据。 |
| blind-3 首次密钥创建竞态 | low | x创建后写入存在短暂空文件窗口；仅同时首次启动或创建时被终止可触发，本地单进程--noreload日常流程不遇到。安全发布/锁机制超出直接改正，按low复杂性规则不新增机制。保留此运行局限。 |
| blind-4 getpass回显回退 | high | 标准库getpass在无法控制终端时先发GetPassWarning再fallback；需将警告转为CommandError，在读取明文前停止，patch并测无账号写入。 |
| blind-5 锁内哈希 | low | set_password在IMMEDIATE内延长写锁，初始化时可能阻塞同库认证写入；将计算直接移至事务前，事务内仍复查并保存。 |
| blind-6 非根目录重启测试 | medium | python -c导入依赖当前目录，与绝对manage.py调用不一致；固定子进程cwd，并从非仓库目录运行该测试。 |
| blind-7 测试共享配置密钥 | low | 重启测试临时DB确实使用项目持久密钥；读取既有密钥不改变演示数据，首次导入会创建配置。不属于账号/业务库污染；增加配置面超过直接修正，按low复杂性规则拒绝，报告保留说明。 |
| blind-8 Unicode初始化重试 | low | full_clean将用户名NFKC规范化，exists使用原值，使等价账号重试报唯一性错；提前规范化为直接改正，补回归。 |
| edge-1 Unicode初始化重试 | low | 与blind-8同根因，提前规范化并测试。 |
| edge-2 退出next自指 | medium | Django LogoutView在success_url等于请求完整路径时render缺失registration/logged_out.html；覆盖成功地址固定/login，补CSRF合法POST回归。 |
| edge-3 首次密钥创建竞态 | low | 与blind-3同根因，同一运行局限；按low复杂性规则拒绝新增发布机制。 |
| edge-4 getpass回显回退 | high | 与blind-4同根因，将GetPassWarning转为受控失败。 |
| verification-1 实际表单未测试 | medium | 既有客户端和HTTP测试均从cookie制造令牌，删除模板令牌仍可能绿；新增解析实际action/method/隐藏字段并提交的回归，验证旧cookie拒绝。 |

## Verification

以下为实施后的计划命令，当前未执行：

- `.venv\Scripts\python.exe -m pip check`
- `.venv\Scripts\python.exe manage.py check`
- `.venv\Scripts\python.exe manage.py migrate --database default`
- `.venv\Scripts\python.exe manage.py init_account`
- `.venv\Scripts\python.exe manage.py test accounts`
- `.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload`

B负责共享配置、依赖及后续迁移串行集成；C复用基础模板、受保护首页及认证守卫。后续 execute(command_name,payload,context) 和 query(name,filters,authenticated_account) 沿用合同，本故事不预建空实现。未通过首个迁移与认证测试前不宣称公共基础已冻结。

最终复验：父代理执行19项测试（16.047s）全部通过，无跳过；pip check、manage.py check、迁移及漂移检查通过。内置评审完成；规格in-review、迭代表review，依用户要求人工验收前不设done。

后续人工验收：用户明确反馈“我已经手动验收了这些”。依据本轮确认记录Story 1.1人工验收通过，规格与迭代表转为done；未声称重新执行自动测试、其他机器验证或全系统课程验收。
