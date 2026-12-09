---
name: Library-Management
type: architecture-spine
purpose: build-substrate
altitude: feature
paradigm: layered-modular-monolith
scope: FR-1至FR-14及NFR-1至NFR-4
status: final
created: 2026-12-09
updated: 2026-12-09
binds: [身份书目, 借还, 管理统计]
sources: [../../prds/prd-Library-Management-2026-12-09/prd.md, ../../prds/prd-Library-Management-2026-12-09/addendum.md]
companions: [TEAM-CONTRACT.md, DELIVERY-RISKS.md, COMPATIBILITY.md, ../../../../architecture.md]
---

# 架构主干：分层模块化单体

技术基线、AD-5方案A及Q4纠错边界均已由团队确认。ADR备选及理由集中于[仓库architecture.md](../../../../architecture.md)。机制上的`[ASSUMPTION]`为快速设计的默认规则，需以实际实现验证，但不能由各模块自行改变；只有真实验证发现不适用才重开对应AD。架构定稿不表示M1/M2通过或运行验收完成。

## Design Paradigm

```mermaid
flowchart TD
  Browser[管理员浏览器] --> Views[身份书目／借还／管理统计页面与表单]
  Views --> Commands[统一应用命令服务]
  Views --> Queries[统一只读查询服务]
  Commands --> Policies[领域规则及撤销规则]
  Commands --> Store[共享ORM模型与不可变审计]
  Queries --> Store
  Store --> DB[(本机SQLite文件)]
```

页面不得直接写模型；查询不得触发业务变更。模块可以依赖公共合同和服务，不得互相调用页面处理函数。无外部消息服务、数据库服务、云提供商或后台任务。

## Invariants & Rules

### AD-1 — 单体与边界 `[ADOPTED：技术基线]`

- **Binds:** 全部模块。
- **Prevents:** 多人各建工程、绕过业务规则或互相调用视图。
- **Rule:** 单Django项目、服务端模板、本地静态文件；唯一写入口`library/commands.py`，统一读入口`library/queries.py`，共同模型`library/models.py`；身份模块可使用Django认证服务但业务写入仍须commands。

### AD-2 — 统一事务 `[ADOPTED：本地SQLite；机制ASSUMPTION]`

- **Binds:** 所有业务命令，NFR-1/3。
- **Prevents:** 先检查后写竞争、业务成功但审计失败、跨进程内存锁失效。
- **Rule:** SQLite本机文件；`transaction_mode=IMMEDIATE`、`timeout=5`、`ATOMIC_REQUESTS=False`。最外层命令事务内重读领域数据、检查收据与版本、判断资格、变更、校验不变量、记审计及收据，一次提交。禁用select_for_update作为SQLite锁保证；事务内无网络、渲染或人工等待；锁超时回滚返回BUSY。

### AD-3 — 借阅不变量 `[ADOPTED: PRD]`

- **Binds:** FR-5至FR-10、FR-12、NFR-1。
- **Prevents:** 同册重复借出、第三本、第二次续借、归还遗失冲突。
- **Rule:** ACTIVE借阅同册唯一；学生ACTIVE计数≤2；renew_count∈{0,1}。借出/续借事务内检查该学生全部当前逾期；续借仅ACTIVE、count=0、今日≤due_on，due_on原值+7天。归还/遗失仅ACTIVE，分别改为RETURNED/LOST，额度取ACTIVE计数，重复结束不得追加有效操作。破损归还备注必填且停借；修复只允许DAMAGED，遗失不能修复；恢复也通过同一不变量校验。

### AD-4 — 当前状态与不可变历史 `[ADOPTED：重登边界；机制ASSUMPTION]`

- **Binds:** 全部业务变更，FR-2/11/12、NFR-3。
- **Prevents:** 永久删除、改写历史、快照覆盖后续无关状态。
- **Rule:** 当前关系表为业务读模型；Operation及UndoRecord仅追加、禁止业务入口更新/删除，撤销标记由UndoRecord关系推导。Operation记录原始输入、触及资源和业务字段前后快照；快照及收据对象统一存TextField标准JSON，由服务校验解析，不用JSONField/JSON1查询；资源依赖独立结构化存储。UndoRecord追加原因及操作身份并恢复目标字段。版本永不回退。新建资料/借阅撤销使用逻辑失效，不删除原行；同一实体书/同一学生可复用原内部ID重登并保留旧快照，不得把其他对象套用该ID；所有外键保护。不得以重放全库或恢复数据库备份实现单条撤销。

### AD-5 — 撤销依赖 `[ADOPTED：团队选择A]`

- **Binds:** FR-12、A-4、归还/遗失/修复/续借及建档撤销。
- **Prevents:** 越过后续业务恢复导致同册重借、额度突破或遗失册可借。
- **Rule:** 采用保守依赖：每次操作记录copy和student资源集合（见合同），共享任一资源的后续有效操作均阻止撤销。按操作ID逆序逐条人工提交，显示阻断操作ID及原因；无自动级联。撤销事务内重新求依赖、恢复候选状态并验同册、额度、册况、引用完整性；失败全回滚。撤销续借还原到期日和次数；撤销归还/遗失恢复ACTIVE及当前逾期；撤销修复恢复DAMAGED。团队于2026-12-09接受此项PRD A-4细化及其比精确依赖多阻断的代价；不据此放宽业务不变量。

### AD-6 — 时间与查询 `[ADOPTED: PRD，机制ASSUMPTION]`

- **Binds:** FR-5/6/7/11/13/14、NFR-4。
- **Prevents:** 浏览器时区绕规则、首页与明细不同口径、撤销后统计漏还原。
- **Rule:** 注入统一Clock，在取得写事务后取一次当前时刻；UTC aware时间存储，北京时间自然日计算，首次+14天、续借原到期+7天、today>due_on才逾期。状态查询来自当前有效资料及ACTIVE借阅；不保存独立额度、可借、逾期或统计计数器。query固定read别名DEFERRED只读事务，与default别名同一DB文件，所有查询显式using(read)，退出前物化结果；execute所有领域读写固定default，不允许全局读路由使资格校验逃出写事务。一个查询响应只使用一个时间及一个数据库读快照；历史保留原到期与结束时间，已还逾期不列当前逾期。

### AD-7 — 会话与实际操作身份 `[ASSUMPTION]`

- **Binds:** FR-1/2、NFR-2。
- **Prevents:** 仅隐藏按钮、共享会话覆盖管理员、后台绕约束。
- **Rule:** Django账号密码哈希、数据库会话、CSRF及模板转义；全部业务页面/数据/收据/历史入口均服务端鉴权，退出注销服务端会话。每个变更显式提交operator_id并验证候选有效，服务端保存姓名学号快照及账号、时刻；不依赖共享session中的全局当前管理员。禁注册可编辑业务模型的Django admin；本地演示不开放公网。

### AD-8 — 请求幂等与冲突 `[ADOPTED：纠错边界；机制ASSUMPTION]`

- **Binds:** 全部业务命令和NFR-1/3。
- **Prevents:** 双击/断网重试重复写、过期页面覆盖新状态、重复撤销。
- **Rule:** request_id为UUID，同账号唯一；摘要含命令、业务数据、operator_id、expected_versions。事务内先核对已成功收据，再核对版本；同ID同内容返回原收据、异内容冲突；失败不留成功收据。同目标仅一条有效结束或撤销；唯一undo.target_operation_id。收据不可撤销，撤销是新的业务命令。首版不支持撤销UNDO；错撤后用新业务登记纠正，仍遵守当前日期、资格与审计规则，不回填借书日期冒充原操作复活。

### AD-9 — 交付与所有权 `[ASSUMPTION]`

- **Binds:** 三人协作、评审机启动与测试。
- **Prevents:** 三套表/状态口径、迁移冲突、依赖本机已有环境才能运行。
- **Rule:** 按TEAM-CONTRACT分工；共享模型、迁移、命令核心B集成，其他人提变更不得自建替代写入口。单主机本地磁盘，默认127.0.0.1:8000，迁移建库、显式初始化共用账号/候选管理员及可复现模拟数据；依赖锁定，静态资源在仓库。评审用配置DEBUG=False；仅本地课程演示可用runserver --insecure服务非敏感静态资源，固定django.contrib.staticfiles.storage.StaticFilesStorage，禁ManifestStaticFilesStorage，README明确其用途。运行时DB/密钥不提交，证据用模拟数据；启动、重启、离线包须实测。

## Consistency Conventions

| 关注点 | 固定合同 |
| --- | --- |
| 身份与数据 | 正整数内部ID，业务号为字符串保留前导0，snake_case字段、统一枚举；完整种子见TEAM-CONTRACT |
| 写入与错误 | 单命令单事务、统一CommandResult或DomainError；HTML表单适配而非另建REST工程 |
| 撤销 | Operation不可变，UndoRecord唯一指向；不回滚版本，不覆盖其他实体快照 |
| 改合同 | 先同步本文件与TEAM-CONTRACT、受影响故事/验收，再由共享文件负责人集成 |

## Stack

| Name | Version |
| --- | --- |
| Python标准构建 | 3.14.11 |
| Django（含模板、ORM、认证及测试设施） | 5.2.20 |
| SQLite（随Python，实际补丁在锁定运行环境时记录） | >=3.31.0 |

版本官网核验与适配依据见根目录architecture.md；SQLite随目标Python的确切补丁待运行验收补录，不能用当前旧解释器的版本冒充。当前工具宿主Python3.9.7不合基线；三台开发电脑验收、依赖文件和启动说明的负责人及门槛见COMPATIBILITY.md。

## Structural Seed

```text
manage.py
config/                 设置、路由、Clock配置
library/models.py       共享持久化模型
library/commands.py     单事务业务入口、收据、撤销
library/policies.py     纯规则／字段恢复规则
library/queries.py      统计、明细、历史、收据查询
library/migrations/     B统一集成
accounts/               A：登录和身份候选
catalog/                A：书目页面
circulation/            B：借还续借遗失修复页面
management_ui/          C：学生、历史、撤销、统计页面
templates/ static/ tests/
```

```mermaid
erDiagram
  Student ||--o{ Loan : borrows
  BookCopy ||--o{ Loan : has
  Operation ||--o| UndoRecord : reversed_by
  Operation ||--|{ OperationResource : touches
  RequestReceipt ||--|| Operation : records
```

Operation快照关联业务ID；认证账号与实际管理员快照分开。部署为浏览器→同一台主机Django→该机本地SQLite；开发、测试及演示用独立DB路径，测试禁止指向演示库。备用恢复只在停服后复制完整DB文件，不能取代审计撤销。

## Capability → Architecture Map

| PRD | 位置 | 约束 |
| --- | --- | --- |
| FR-1/2 | accounts、命令审计 | AD-7/8 |
| FR-3/4 | catalog、management_ui、共享模型 | AD-1/4/9 |
| FR-5/6/7 | circulation、commands/policies | AD-2/3/6/8 |
| FR-8/9/10 | circulation、commands | AD-2/3/4 |
| FR-11/12 | management_ui、queries/commands | AD-4/5/8 |
| FR-13/14 | queries、management_ui | AD-6 |
| NFR-1/3 | commands、DB、并发/故障测试 | AD-2/3/4/5/8 |
| NFR-2 | 所有受保护入口 | AD-7 |
| NFR-4 | Clock、queries/policies | AD-6 |

## Deferred

- Q1技术选择、Q2依赖粒度、Q4纠错边界已关闭；三机实测及评审环境在COMPATIBILITY跟踪，Q3工时/实名在排期中关闭。它们不再阻止架构定稿，但分别影响实施就绪与可信工期。
- 机制假设（事务、日志、查询连接、认证及幂等）为共同实现规则；若首条垂直链或NFR验收失败，重开对应AD并同步所有调用方，不能局部绕过。
- 页面视觉布局在后续故事决定；不得改变共享字段、操作流程或隐私边界。
- 索引性能优化待模拟数据慢查询证据；此时不放松事务和唯一约束。
- 生产公网部署、多主机、外部数据库迁移在出现真实部署要求时重开AD-2/7/9；不作为首版隐含承诺。
- PRD范围外能力维持范围外；实验A、课程交付与门禁按补充材料另行落实，不由架构豁免。
