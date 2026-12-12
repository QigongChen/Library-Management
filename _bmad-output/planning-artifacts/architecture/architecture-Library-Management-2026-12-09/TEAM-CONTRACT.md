---
title: 三人数据与接口合同
status: final
updated: 2026-12-12
---

# 三人数据与接口合同

受[主干AD-1至AD-9](ARCHITECTURE-SPINE.md)约束，技术基线、保守撤销依赖及纠错边界已确认。设计默认机制作为三人共同合同；若实现验证发现不适用，先改合同再同步调用方，不各自另造规则。本文同时保留获批设计与注明日期的实装接口回写，合同本身不替代测试或人工验收证据。

## 数据约定

字段名用snake_case；内部ID正整数，JSON表示为整数；册号、班级和学号是去除首尾空白的字符串，保留前导0，大小写保持原样、唯一性按精确值；必填项拒绝空白。UI长度与后端一致：册号64、书名200、作者100、班级64、学号32、姓名100、原因/备注1000字符。FK默认PROTECT，原始业务资料、Operation、UndoRecord没有永久删除入口。

| 实体／负责集成者 | 固定字段与约束 |
| --- | --- |
| BookCopy／B集成A需求 | id, copy_code全历史唯一, title, author, condition=GOOD/DAMAGED/LOST, is_effective, version；可借是派生值，不存AVAILABLE/BORROWED副本 |
| Student／B集成C需求 | id, class_name, student_no, name, is_effective, version；(class_name,student_no)全历史唯一 |
| Loan／B | id, copy_id, student_id, borrowed_on, due_on, renew_count, status=ACTIVE/RETURNED/LOST/VOIDED, ended_at可空, return_condition可空, damage_note可空, version |
| Operation／B | id（提交序列）, kind, account_id, operator_id及姓名/学号快照, occurred_at, 原始输入, before_fields/after_fields, schema_version=1；只追加 |
| OperationResource／B | operation_id, resource_type=COPY/STUDENT, resource_id；每一组合唯一，资源实体存在，即使已逻辑失效仍可关联 |
| UndoRecord／B | id, target_operation_id唯一, undo_operation_id唯一, reason, account与operator快照, occurred_at；原Operation不改写 |
| RequestReceipt／B | (account_id,request_id)唯一, payload_hash, operation_id唯一, result_json；仅业务成功时同事务落库 |
| Operator／A | id, name, student_no, active；首版候选1至2人，由初始化配置，不增加管理候选的业务页面 |

Operation kind固定为REGISTER_COPY、REGISTER_STUDENT、BORROW、RENEW、RETURN、MARK_LOST、REPAIR、UNDO。登录/退出为认证动作，不伪装为可撤销业务。Operation的is_undone由UndoRecord推导，不原地改日志。请求收据不因撤销失效；其表示原请求当时已执行，重发不能让原操作重新生效。

原始输入、字段快照、result_json均用TextField存标准库json编码的对象（UTF-8语义、禁NaN、schema_version=1），由B统一序列化／校验，读取后才成为合同中的对象；不使用JSONField，不在SQL里查询JSON路径。依赖、资源、操作类型和唯一键必须落结构化列，不藏进文本；因此不额外依赖SQLite JSON1扩展。

资料建档撤销：无后续有效引用才置is_effective=false；默认查询排除失效资料，总册数也排除撤销建档的册。`[ADOPTED Q4]` 仅同一本实体书／同一名学生重登可复用原内部ID，追加REGISTER操作重新生效，允许修正其他资料，不创建第二个相同业务号；历史通过原操作快照保留原值。不得把别的实物或别的学生套用旧ID。重登页面须明确显示原对象ID和资料，让操作者声明是同一对象；该声明留在本次操作输入快照，系统不冒充能自动验证现实身份。

借阅DB约束：`copy_id WHERE status='ACTIVE'`部分唯一索引；renew_count在0/1；ACTIVE的ended_at为空，RETURNED/LOST的ended_at非空；RETURNED必须有GOOD/DAMAGED状况、DAMAGED必须有备注。已撤销BORROW的Loan变VOIDED，保留原字段。所有有效Loan须指向有效资料。学生两册及册况相容性在统一事务检查，不能仅靠单行CHECK。

时间：业务日期YYYY-MM-DD；存储时刻UTC aware，输出ISO8601含时区，显示北京时间。Clock固定使用UTC+08:00的北京时间日期，不依赖Windows是否安装IANA时区库；每命令在取得写锁后取一次时刻，每查询响应也只取一次。测试Clock只能由测试配置注入，公开请求无改时间字段。version初始1，每次相关有效变更和撤销递增，绝不恢复旧version。

## 命令及适配入口

内部统一签名：`execute(command_name, payload, context) -> CommandResult`；`context`包含经服务器认证的account、显式operator_id、request_id和expected_versions。表单不接受account_id、操作时刻、due_on或renew_count作为可信输入。所有成功命令产生一个Operation与一个收据。内层策略不能自开／提交事务。

| 方法与路径（HTML表单） | command_name与payload | expected_versions资源 |
| --- | --- | --- |
| POST /copies | REGISTER_COPY: copy_code,title,author | 新键无需版本；重新生效需原COPY版本 |
| POST /students | REGISTER_STUDENT: class_name,student_no,name | 新键无需版本；重新生效需原STUDENT版本 |
| POST /loans | BORROW: copy_id,student_id | COPY及STUDENT |
| POST /loans/:id/renew | RENEW: loan_id | LOAN及所属COPY/STUDENT |
| POST /loans/:id/return | RETURN: loan_id,return_condition,damage_note | LOAN及所属COPY/STUDENT |
| POST /loans/:id/lost | MARK_LOST: loan_id | LOAN及所属COPY/STUDENT |
| POST /copies/:id/repair | REPAIR: copy_id | COPY |
| POST /operations/:id/undo | UNDO: target_operation_id,reason | 目标所触COPY/STUDENT及被恢复的LOAN |

REGISTER_COPY/REGISTER_STUDENT若重新生效旧ID，还必须在payload提交布尔值`same_entity_ack=true`，并提交旧资源版本；新建资料不传该字段。HTML checkbox显式value="true"，统一适配器仅把字符串"true"转为布尔true，未提交视为false，其他值拒绝；重新生效时false返回INVALID_INPUT。registration_preview同时返回`existing_record`（COPY为copy_id/copy_code/title/author，STUDENT为student_id/class_name/student_no/name；无旧键为null）供页面展示原对象。该声明及原字段均进入不可变操作快照；不能仅因业务键相同就默认为同一现实对象。

所有版本由页面查询获得并显式提交；涉及LOAN时服务器从Loan解析真实copy/student再验证提交的集合，缺少、多出、错配资源均拒绝。写事务内先查已成功收据，同ID同内容直接返回，不因旧版本而报错；新请求才检查版本与领域资格。命令触及的COPY/STUDENT版本递增，涉及Loan也递增。建档初始版本为1。

CommandResult固定为`{operation_id, request_id, affected_ids, versions, message}`。DomainError固定为`{code, message, field_errors, blocking_operation_ids, retryable}`；内部错误和SQL不得直接展示。业务拒绝不产生成功Operation/收据。

共享写核心为“操作建好后追加关联行”提供一个可选钩子`Mutation.after_create(operation, identity)`：在Operation及其OperationResource写入后、RequestReceipt写入前、仍在同一IMMEDIATE事务内调用；未设置时行为与此前完全一致。它存在的唯一理由是`UndoRecord.undo_operation`必须引用execute刚创建的Operation，而策略在Operation存在前就返回了Mutation。目前仅UNDO使用，签名与调用点见`library_core/commands.py`。

`expected_versions`和返回的`versions`均为对象，键为`COPY:正整数ID`、`STUDENT:正整数ID`或`LOAN:正整数ID`，值为正整数；例如`{"COPY:12":3,"STUDENT:8":2}`。HTML隐藏域存该对象的JSON，由统一表单解析器验证，不接受数组形式。`affected_ids`固定为`{copy_ids:[],student_ids:[],loan_ids:[]}`；空项保留。`field_errors`是字段名到错误字符串数组的对象，非字段错误用`__all__`；`blocking_operation_ids`是整数数组；retryable为布尔值。request_id为标准带连字符UUID字符串。

错误优先级：身份／CSRF→基本格式→已有收据及摘要→资源存在性→版本→依赖→领域规则。错误码：AUTH_REQUIRED、OPERATOR_REQUIRED、INVALID_INPUT、NOT_FOUND、IDEMPOTENCY_CONFLICT、STALE_VERSION、DEPENDENCY_EXISTS、COPY_UNAVAILABLE、LIMIT_REACHED、OVERDUE_BLOCKED、RENEW_NOT_ALLOWED、ALREADY_ENDED、ALREADY_UNDONE、BUSY、INTERNAL_ERROR。版本冲突后刷新再判断领域原因，不让旧表单强制成功。

HTML成功POST用303跳转到受保护收据/详情；验证错误400、业务或版本冲突409、锁竞争503。未登录HTML跳登录页，若以后提供JSON入口则返回401；CSRF失败403。失败页面不得返回受保护业务内容。认证入口：GET/POST /login、POST /logout；登录后仍要选本次操作身份。收据查询GET /requests/:request_id只允许已登录共用账号查看；响应丢失可查询，404表示查询时尚无已提交收据，仍只能用同一请求ID重试，不能据此新建ID。

不另建REST服务；所有页面适配同一内部合同。后续需要JSON也只能是同一execute/query的适配器，不复制业务规则。

借出确认新增只读 `query('borrow_form', {copy_id,student_id}, account)`：两个ID为严格正整数；未知参数拒绝。GET /loans适配器只把有界ASCII十进制ID转为整数，重复参数拒绝。一次read快照返回 `{as_of,today,copy,student,versions}`，copy/student沿用copies/students元素投影，versions恰好COPY及STUDENT两键。不存在或失效返回NOT_FOUND。该查询仅作确认，POST仍提交原版本并锁内复核。GET /loans无ID选册，仅copy_id选学生，两ID均有时确认；每步仅使用一个query快照。

## 状态变更与撤销矩阵

| 操作 | 前置与有效结果 | 撤销恢复的业务字段 |
| --- | --- | --- |
| BORROW | 有效GOOD册无ACTIVE；学生无当前逾期且ACTIVE<2；新增ACTIVE，今日+14，count=0 | 新Loan置VOIDED；册况不变 |
| RENEW | ACTIVE、count=0、today≤due_on、学生无当前逾期；due_on+7、count=1 | 原due_on、count=0 |
| RETURN GOOD | ACTIVE→RETURNED，记录结束时刻，册GOOD | Loan原ACTIVE字段、册原condition |
| RETURN DAMAGED | 备注非空；ACTIVE→RETURNED，册DAMAGED | Loan原ACTIVE字段、册原condition；原备注仍在Operation |
| MARK_LOST | ACTIVE→LOST，册LOST | Loan原ACTIVE字段、册原condition |
| REPAIR | 有效DAMAGED且无ACTIVE；condition→GOOD | condition→DAMAGED |
| REGISTER_* | 建档或按Q4重新生效 | 恢复失效状态及原资料字段；不得破坏引用 |

撤销不是重新执行当年的借出命令：恢复借阅即使今天已经逾期也可以，但要占用额度、恢复当前逾期，并阻断后续新借／续借。不得把今天的“无逾期”借出资格用于拒绝正常的逾期借阅恢复。恢复仍不得超过2册、同册重复ACTIVE或与LOST/DAMAGED册况冲突。

快照仅列操作实际修改的业务字段；不保存整个Student/Copy对象然后整体覆盖，不快照借阅额度或统计。撤销版本一律递增；新Loan撤销为VOIDED而不是删除。每种kind有明确恢复函数，schema_version未知必须拒绝并报告，不能尝试泛化更新任意模型字段。

## 依赖算法（Q2已确认：方案A）

资源集合：REGISTER_COPY及REPAIR为COPY；REGISTER_STUDENT为STUDENT；BORROW/RENEW/RETURN/MARK_LOST为所属COPY与STUDENT。UNDO审计复用目标资源集合，但**不作为后续可撤销业务依赖节点**；借此撤销后可以继续沿原链向前，不会被自己的UNDO永远阻断。Q4已确认首版不允许撤销UNDO，错撤后只能新建业务登记；新登记仍受当前日期、资格和审计约束，不能回填日期或复活原操作。

在IMMEDIATE事务中，对目标T查询：id>T.id、kind非UNDO、没有UndoRecord指向、且OperationResource与T交集非空的操作。存在任意结果即DEPENDENCY_EXISTS，返回ID从大到小和共享资源原因；其中有别的资源后续依赖时，继续查询对应操作，直到可撤销叶子。无依赖才执行候选恢复并重验不变量；不缓存预览的“可撤销”结论。Operation ID代表串行写入顺序，不以相同时间戳排序；空洞允许。

这是一种明确的保守依赖定义，会拦住同学生另一册看似无关的后来操作。团队已选择A并接受可能额外撤销及重登正确记录的副作用；不把它描述为精确语义依赖，也不自动级联。旧操作及其撤销证据永久保留在业务历史中，新登记不覆盖它们。

示例：借A→归还A→学生借B→借C。撤销归还A先提示借C/借B；即使只处理册链也不能恢复成3笔。若借C后来归还，先撤销该归还会恢复C并重新占额度，再沿链处理，所有中间状态也要合法。借A→破损归还→修复→借给另一学生：先撤销新借、再撤销修复、再撤销旧归还。任何一步失败只回滚该步，之前已明确执行的撤销仍是有效记录，不冒充一次批量原子撤销。

## 查询合同

统一`query(name, filters, authenticated_account)`，全部只读。名称：copies、students、loans、history、overdue、dashboard、request_receipt、undo_preview、registration_preview。通用返回`{as_of, today, items, total, page, page_size}`；dashboard返回四项值及as_of/today。默认每页20、最大100；过滤值参数化，不拼SQL。history保留原始操作、撤销标记、前后到期日及结束方式。

所有同一响应内的明细、总数、统计用**显式DEFERRED只读事务**保持同一快照（不使用全局IMMEDIATE的atomic把所有查询也变为写锁竞争）；该边界由B封装，C只能调用，禁止在其中写session或业务。不同HTTP响应可以因新提交而改变，显示as_of并刷新，不承诺跨页面冻结全库。

连接约定：`default`为IMMEDIATE写连接，`read`为DEFERRED只读连接；两者NAME解析到同一个绝对本地DB文件，read连接初始化`PRAGMA query_only=ON`。query使用`transaction.atomic(using='read')`，内部每个ORM查询显式`.using('read')`，结果在退出事务前全部物化，禁止返回惰性QuerySet给模板。execute内所有领域读写只能走default；禁止全局路由把写事务的资格查询送到read。认证/session及迁移只用default，不允许对read执行迁移。测试显式把两个别名指向同一临时文件，禁止误指演示库；并发测试另建独立连接验证真实提交。

以下字段是最小返回合同，不由页面自行改名。所有列表默认id降序，overdue按due_on升序再loan_id升序；分页参数page从1起。可选过滤字段缺省为不筛选，空字符串视为未筛选；未知过滤字段400。册号精确匹配，书名/姓名为子串匹配，班级和学号精确匹配；多个过滤条件用AND。

| query | filters（除page/page_size外） | 每个items元素字段 |
| --- | --- | --- |
| copies | copy_code,title | copy_id,copy_code,title,author,condition,version,is_available,unavailable_reasons,current_loan_id |
| students | class_name,student_no,name | student_id,class_name,student_no,name,version,active_loan_count,has_overdue |
| loans | copy_code,title,class_name,student_no,name,status | loan_id,copy_id,copy_code,title,student_id,class_name,student_no,name,borrowed_on,due_on,renew_count,status,ended_at,return_condition,damage_note,is_overdue,overdue_days,versions |
| history | copy_code,title,class_name,student_no,name | operation_id,kind,copy_id可空,student_id可空,loan_id可空,原始输入,前后业务字段,occurred_at,account显示名,operator_name,operator_student_no,is_undone,undo_record可空 |
| overdue | class_name,student_no,name,copy_code,title | loan_id,copy_id,copy_code,title,student_id,class_name,student_no,name,due_on,overdue_days |

history中的原始输入/前后业务字段键固定为`input`、`before_fields`、`after_fields`，账号显示键为`account_name`；undo_record固定为`{undo_operation_id,reason,occurred_at,operator_name,operator_student_no}`。Loan中的versions包含LOAN及所属COPY/STUDENT。copies的unavailable_reasons为有序代码数组（LOST、DAMAGED、ON_LOAN），可有多项；is_available等价于该数组为空；current_loan_id无在借时为null。失效资料可在history、undo_preview及registration_preview中返回，不能通过正常列表选入新业务。

建档重登另设受保护只读`registration_preview`（GET /registrations/preview）：filters为resource_type=COPY/STUDENT及对应copy_code或class_name＋student_no，精确查询含失效的旧键；返回`{as_of,resource_type,existing_id,existing_record,is_effective,versions,can_reregister}`。existing_record形状见命令合同。无旧键时existing_id/existing_record/is_effective为null、versions为空对象、can_reregister=false，此时应走新建而非重新生效；已有效时can_reregister=false；已失效且无有效引用时为true，返回原ID及当前版本供重新生效表单使用。此预览、undo_preview和history可读取失效资料，不在正常选择列表混入。POST仍重查引用与版本；预览不能保证随后成功。

完整BORROW数据例：payload=`{"copy_id":12,"student_id":8}`，context中的request_id为`e87629a0-31e2-4bb1-b065-cf7c01cc9d77`、operator_id为1、expected_versions=`{"COPY:12":3,"STUDENT:8":2}`；account由服务端会话提供。成功返回`{"operation_id":101,"request_id":"e87629a0-31e2-4bb1-b065-cf7c01cc9d77","affected_ids":{"copy_ids":[12],"student_ids":[8],"loan_ids":[33]},"versions":{"COPY:12":4,"STUDENT:8":3,"LOAN:33":1},"message":"借出成功"}`。例子为模拟协议值，非已产生的操作或测试结果。

dashboard固定返回`{as_of,today,total_copies,available_copies,on_loan_copies,overdue_loans}`，不加items封套。request_receipt过滤键request_id，返回`{as_of,request_id,result}`；result为原CommandResult。

### undo_preview 实装合同（2026-12-12 回写）

`query('undo_preview', {operation_id}, account)` 仅接受一个有界正整数操作编号，经同一 read 快照返回以下 17 个顶层字段，不使用 items 分页封套：

`{as_of,today,operation_id,kind,occurred_at,schema_version,copy_id,student_id,loan_id,can_undo,cannot_undo_code,cannot_undo_message,blocking_operations,violations,undo_record,versions,resources}`

- `as_of` 为本次查询时刻，`today` 为北京时间业务日期；`occurred_at` 为目标操作的北京时间 ISO 时刻。`copy_id/student_id/loan_id` 不适用时为 null。
- `blocking_operations` 按操作编号降序，每项为 `{operation_id,kind,occurred_at,shared_resources}`；`shared_resources` 是 `COPY:n`/`STUDENT:n` 版本键数组，时刻同为北京时间 ISO 格式。
- `violations` 每项为 `{code,message}`。有后续阻断时不进行恢复试算，故阻断与违规结果不同时出现。3.4 的建档试算可返回 `EFFECTIVE_REFERENCE`，禁止在仍有未撤销借阅引用时撤销建档。
- `can_undo=true` 时 `cannot_undo_code=null`，消息说明可撤销；否则返回原因码和中文说明。`UNDO` 自身不可撤销。
- `undo_record` 无撤销记录时为 null；已有时为 `{undo_operation_id,reason,occurred_at,operator_name,operator_student_no}`，时刻使用北京时间 ISO 格式。
- `versions` 为目标涉及且仍存在资源的当前版本字典，键为 `COPY:n`/`STUDENT:n`/`LOAN:n`。
- `resources` 为目标及阻断项涉及的册/学生只读展示字典，键为 `COPY:n` 或 `STUDENT:n`。册值为 `{copy_code,title,condition,is_effective}`；学生值为 `{class_name,student_no,name,is_effective}`。此纠错预览可展示失效资料，不将其混入正常业务选择列表。

`can_undo` 仅表示本次预览的依赖及候选恢复判断，不构成 POST 授权。提交在写事务内重查身份、版本、依赖和恢复规则；预览不触发写入。当前预览的快照形态检查与提交的字段级恢复校验仍存在深度差异，异常外部快照可能在预览后被提交拒绝；该技术债见 E3 回顾 F6，本次合同回写未修改代码。以上字段直接核对 `history/undo.py` 的 `undo_preview/_blocking/_undo_record/_resources`，不沿用原回顾“14 键”的误计。

### 当前 HTTP 层复用关系

`history/views.py` 直接从 `loans.views` 导入 `failure` 和 `receipt_redirect`，分别复用失败响应及成功 303 收据跳转。这是现有跨应用视图层依赖；修改这两个函数的签名或行为需同时核对 history 调用点。业务读写仍分别经统一 `query/execute`。本次仅补合同说明，未下沉 helper 或消除该耦合；后续重构另行验证。

- 总册数：is_effective的BookCopy数，含破损/遗失，不含撤销建档。
- 可借册数：有效、GOOD且无ACTIVE的册数；在借册数：ACTIVE对应册数。
- 当前逾期笔数及明细：ACTIVE且due_on<today；逾期天数=today−due_on。
- 学生当前册数／资格使用同一ACTIVE查询；历史曾逾期根据保存的到期日和结束日期判断，撤销项明确失效，不混入当前状态。

## 三人边界与协作

| 暂定角色（非实名） | 负责模块与交付 | 必须遵守的接缝 |
| --- | --- | --- |
| A | 登录/退出、管理员选择、书目建档查询、基础模板、启动说明与静态资源 | 调execute登记书目；不直接ORM写业务、不保存全局当前操作者；与B对接认证上下文 |
| B | 共享模型/迁移、Clock、execute及事务、借还续借遗失修复、撤销核心、请求收据 | 唯一负责共享文件集成；接受A/C的字段需求后先改合同；无独立统计口径 |
| C | 学生页面、历史与撤销页面、逾期/首页统计、NFR证据整合及视频组织 | 学生建档和撤销只调execute；所有列表调query；同时协助B设计撤销反例测试，不能另实现undo |

B的负担最大，不能按“三个模块一样大”排期。A/C并行承担用例、页面及运行验证，B集中状态机；测试案例与预期由三人共同确认。后续Codex也必须按此分工交接，不用三份互相冲突的提示词各造模型。

并行开始前冻结本合同和首个共享迁移；每项合同改动列出受影响模块及验收，由B串行合入共享文件。A/C自己的分支可以基于明确返回形状写页面，但提交时必须联调真实服务。迁移冲突以真实schema合并并从空库验证，不删除已使用的迁移假装无冲突。

Story 2.2：students及borrow_form.student保留原字段，新增active_due_dates、overdue_due_dates（排序ISO日期数组，每笔ACTIVE一项，允许重复），borrow_block_code（OVERDUE_BLOCKED优先于LIMIT_REACHED，否则null）、borrow_eligibility_message（中文资格及处理建议）。仅ACTIVE参与；due_on<北京today才逾期。读写共用纯资格解释函数，分别在已有read快照/default写锁内物化事实；错误消息直接携带锁内日期，不在错误页另查。

Story 2.3：GET /loans/records使用loans查询（原投影保留，增加嵌套copy/student及续借资格）；GET /loans/:id/renew使用renew_form，严格loan_id，返回as_of/today、loan_id/status/borrowed_on/due_on/new_due_on/renew_count、copy/student、三versions及can_renew/renew_block_code/renew_eligibility_message。所属资源取真实Loan。RENEW领域优先级ALREADY_ENDED→RENEW_NOT_ALLOWED→OVERDUE_BLOCKED；满额不阻断。成功仅due_on/count改变并递增LOAN/COPY/STUDENT版本，快照只含修改业务字段。列表支持原文字过滤、ID、status及分页；确认与提交鉴权、原号恢复，旧借出路由保留。

Story 2.4：受保护的GET /loans/:id/return与GET /copies/:id/repair分别调用只读return_form（仅loan_id）和repair_form（仅copy_id），ID必须为正整数。单一read快照返回as_of、today、copy及versions，归还另含loan_id、status、borrowed_on、due_on、student及can_return/return_block_code/return_eligibility_message，修复另含can_repair/repair_block_code/repair_eligibility_message。失效或不存在的资料返回NOT_FOUND。确认中的资格和版本须在提交时重新核验。

RETURN接受GOOD或DAMAGED。破损备注去除首尾空白后须为1至1000字符，完好归还可留空。格式错误返回INVALID_INPUT及相应字段错误。版本检查后，已结束的借阅返回ALREADY_ENDED，遗失册返回COPY_UNAVAILABLE。归还按服务端时刻结束借阅，递增LOAN、COPY及STUDENT版本。REPAIR只接受有效DAMAGED且无ACTIVE的册，其他有效册返回COPY_UNAVAILABLE，仅递增COPY版本。两种操作均只快照实际修改的业务字段。归还备注和记录在修复后仍可通过借阅列表查询。成功POST返回303到原号收据，提交失败保留原请求供恢复。

Story 2.5：受保护的GET /loans/:id/lost调用mark_lost_form，仅接受严格正整数loan_id，无额外参数。单read快照返回as_of、today、loan_id、status、borrowed_on、due_on、copy、student、三versions及can_mark_lost/mark_lost_block_code/mark_lost_eligibility_message；loans元素增加can_mark_lost。不存在或失效资料返回NOT_FOUND。MARK_LOST仅接受loan_id；先校验三版本，再按ALREADY_ENDED→COPY_UNAVAILABLE（册已LOST）判断领域资格。成功只把Loan.status与Copy.condition置LOST，ended_at取锁后服务端时刻，三版本各加一，保留原学生、日期及续借次数；快照只含实际修改字段，资源关联COPY/STUDENT。POST显式确认及选择管理员，成功303到原号收据；失败保留原号和内容，可补选失效管理员。遗失记录显示结束时间并与归还区分，退出当前额度/逾期，册仍计有效总册且不可借、不可修复。

Story 4.1：独立reports模块注册既有overdue查询，GET /overdue通过统一query边界获取名单，不要求声明操作者。仅ACTIVE、due_on<服务端北京today且学生/册均有效的借阅参与，保持上述字段、筛选、分页和due_on/loan_id升序合同。页面显示查询时刻和逐笔名单，GET筛选和翻页保留条件，重复参数拒绝；错误页不返回业务行，页面防缓存。名单只供人工核对提醒，不发送消息、不建立任务、不新增业务记录/版本/审计/收据。恢复状态先用夹具独立验证，与3.3真实撤销命令的联调另行复验；不新增JSON HTTP API或迁移。


## 2026-12-12 人工复核增量

AD-4/8 的只追加约束由 `library_core.0003` 的 SQLite 触发器同时保护 Operation、OperationResource、RequestReceipt、UndoRecord，拒绝直接 UPDATE、DELETE 及主键/唯一键冲突的替换插入。SQLite 文件和 DDL 权限需要系统级管理。测试清理由专用测试运行器在 flush 事务内撤下并恢复保护，常规业务入口继续受保护。

业务文本共用 `library_core.text.business_text`，先 strip 后拒绝 Unicode Cc，含内部换行/制表符、C0/C1 与 DEL；trim 后长度和必填约束沿用各字段合同。覆盖册资料、学生资料、管理员候选、归还备注、撤销原因及复用字段校验的查询入口，保留原请求摘要。历史快照与旧资料不批量清洗，撤销恢复仍按保存的快照进行。密码和账号由认证模块处理。该增量来自用户第 10、14 项人工选择，见根目录 decision-log.md。
