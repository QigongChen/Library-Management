---
title: 'Story 1.2 每次业务提交时声明实际管理员'
type: 'feature'
created: '2026-12-11'
status: 'done'
baseline_commit: 'f9ac980c7c4d7047b9ef09e2b928971dd132c0bf'
route: 'dispatch'
review_loop_iteration: 0
story_key: '1-2-每次业务提交时声明实际管理员'
context: ['_bmad-output/project-context.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

共用账号下，每次变更显式声明实际管理员。仅交付1.2的候选初始化、复用选择字段、身份上下文与快照，用隔离命令替身验收AC-1.2.1～5。

## Boundaries & Constraints

沿用1.1认证和技术栈；不在session存当前操作者，不信任表单账号、姓名学号或时间。身份选择是声明。无候选管理页面、演示业务提交路由、书目/学生/借还、Operation或收据表。候选不是登录账号。

替身仅证明公共身份接口和快照；首次真实业务写入仍须在1.3由B集成事务、Operation及收据，再验证真实落库。人工验收前不得done。M1/M2沿用用户已确认通过的记录，不代表三机实测。

## I/O & Edge-Case Matrix

| 场景 | 输入 | 预期 |
| --- | --- | --- |
| 初始化 | JSON配置1～2人，name/student_no | 去首尾空白，保留前导零；姓名100、学号32，拒绝空白/超长 |
| 重试 | 相同配置 | 同学号同姓名不变；不恢复停用状态、不改账号密码 |
| 拒绝配置 | 重复学号、0/超过2人、冲突旧资料、未知字段 | 整批拒绝且不部分写入；现存与新增合计最多2人 |
| 提交 | 已认证账号、有效operator_id | execute替身收到当前账号和显式ID，快照含账号ID、姓名学号及服务端UTC aware时间，可显示北京时间 |
| 拒绝身份 | 缺失、格式错误、未知、停用ID | OPERATOR_REQUIRED，无下游调用或写入；匿名优先AUTH_REQUIRED |
| 双窗口 | 同账号同session分别提交两个ID | 两次结果各自正确，不共享选择；伪造快照字段无效 |

</frozen-after-approval>

## Code Map

- `accounts/guards.py`：复用require_authenticated_account及错误形状。
- `accounts/models.py`、`accounts/migrations/`：当前无业务模型，可新增Operator。
- `accounts/management/commands/init_account.py`：保持密码及幂等行为。
- `accounts/tests/test_auth.py`、`test_restart.py`：保留1.1的19项回归。
- `config/settings.py`：已有default IMMEDIATE；本故事无业务查询，不加read别名。

## Tasks & Acceptance

- [x] `accounts/models.py`、`accounts/migrations/0001_initial.py`：Operator(id,name,student_no,active)，学号唯一；新增表，不改现有账号。
- [x] `accounts/management/commands/init_operators.py`：`--config 路径`读UTF-8 JSON数组，先校验整批，再用default事务检查旧值/数量并幂等创建；不覆盖旧资料。
- [x] `accounts/forms.py`、`templates/accounts/_operator_field.html`：复用显式operator_id选择，无默认选择，仅有效候选、标签显示姓名学号；不新增产品页面。
- [x] `accounts/operator_context.py`：构造account/operator_id/request_id/expected_versions上下文，account取request.user；请求中无合法身份立即拒绝。供后续服务调用的快照函数重新校验有效身份，返回不可变值，不返回可变模型作快照。
- [x] `accounts/clock.py`：UTC aware服务器时间及固定UTC+08:00显示；快照接收服务器提供的同一时刻，未来execute必须在获写锁后调用，公开请求不能注入时间。
- [x] `accounts/tests/test_operators.py`、`test_operator_context.py`：覆盖矩阵、实际字段渲染/提交；测试专用URL/命令替身验证两个窗口、CSRF和注销拒绝，替身不得注册生产路由。
- [x] `README.md`、`_bmad-output/implementation-artifacts/story-1-2-verification.md`：提供模拟配置、执行结果、人工验收和B/C调用顺序；仅实测后更新状态。

Given 1～2名候选，When初始化和重试，Then无重复/密码变化，非法配置整批拒绝（.1）。Given有效会话，When逐次选择身份，Then上下文与快照匹配服务端账号、身份和时间（.2）。Given无效身份，When提交，Then OPERATOR_REQUIRED且替身无调用、无成功记录（.3）。Given同会话双窗口，When分别选不同人，Then不串身份且session无选择（.4）。Given无业务表单，When运行命令替身，Then明确验证统一execute签名而不声称真实审计落库（.5）。

## Implementation Notes

2026-12-11：新增Operator及迁移、整批幂等初始化、复用字段、只读上下文及冻结快照；未增加生产业务路由或审计表。全部37项测试通过（含1.1原19项、临时文件库空库迁移和重试），pip/Django/迁移一致性检查通过。详细逐AC证据及待人工步骤见story-1-2-verification.md。三路内置评审由后续流程记录；人工验收前保持in-progress。

2026-12-11最终复验：所有保留的patch项已修正，父代理独立运行43项测试（17.325s）全部通过，无跳过。pip/Django/迁移漂移检查通过。三路内置评审完成，逐条处置见下表；规格保持in-review，迭代表review，人工验收前不设done。

## Spec Change Log

## Review Triage Log
| 来源 | 判定 | 核实及处理 |
| --- | --- | --- |
| parent-1 execute签名 | medium | 差异审计发现替身/文档采用关键字展开，与合同三参数不符；已恢复execute(command_name,payload,context)，相关9项测试通过。 |
| blind-1 UTF-8 BOM | medium | utf-8读取保留BOM，json.loads会拒绝Windows常见保存格式；patch用utf-8-sig并测带BOM初始化。 |
| blind-2 孤立代理码点 | low | JSON转义可产生不能UTF-8编码的字符串，原校验通过后SQLite编码异常；patch在写入前编码校验并转CommandError，确保整批拒绝。 |
| blind-3 表单与守卫ID格式 | low | ModelChoiceField可能接受空白或Unicode数字，服务守卫更严格；实际模板只输出规范ID，篡改值由守卫安全拒绝，不会误执行。日常输入不触发，新增字段分支超过直接修正，按low复杂性规则拒绝。 |
| blind-4 缓存账号状态 | medium | 上下文建立后通过DB停用/删除账号，缓存对象仍可通过快照认证；patch在default重查当前有效账号，并测DB更改但对象未改的路径。 |
| blind-5 合同测试输入 | medium | 替身用UUID对象和小写版本键，不能证明调用遵守字符串UUID与COPY键；patch改用规范值，断言第三参数的请求号和非空版本映射不变。 |
| blind-6 真正写锁证据 | low | 普通TestCase的atomic是保存点，不能证明新锁获取；本故事报告明确替身不证明真实业务事务/并发，生产execute尚未引入。暂不新增锁演示，1.3首次真实写入按既定合同另验，不把此测试当锁证据。 |
| blind-7 完整错误及渲染 | medium | 既有拒绝断言仅code，不足防错误字段或partial提示回归；patch补完整字段及真实绑定表单错误渲染。 |
| edge-1 孤立代理码点 | low | 同blind-2，json.loads允许转义值而SQLite编码失败；同一写入前校验修复。 |
| verification-1 增补第二候选 | medium | 现有用例仅空库创建/原样重试/超额拒绝，未覆盖非空库合法新增；patch同时测试仅新候选及新旧候选配置，保留旧资料并验证重试。 |

## Verification

待实施后执行：`.venv\Scripts\python.exe -m pip check`、`manage.py check`、`manage.py makemigrations --check --dry-run`、`manage.py test accounts --verbosity 2`，以及临时文件库空库迁移/重复初始化。报告逐AC结果并完成三路内置评审。

人工检查显式初始化及重试、非法配置拒绝、隔离双窗口/快照测试输出；当前无业务提交页面，实际业务表单联调留到1.3。B接管模型迁移、快照与服务层锁内复查；A/C复用字段和上下文，不写全局身份。

后续人工验收：用户明确确认Story 1.2人工验收通过，规格及迭代表转done；本轮仅更新记录，1.3尚未开始。
