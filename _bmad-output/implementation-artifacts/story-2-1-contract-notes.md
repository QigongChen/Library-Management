# Story 2.1 实施调查与接缝

2026-12-12（北京时间）；基线 `0fda9ef74c6f519a37654936dafbbf79e7760e11`。E1四故事已验收done，2.1为backlog；本文件为规划，不表示新增功能或测试已完成。

## 可复用代码

- `library_core/commands.py`：execute拥有最外层default IMMEDIATE事务；获锁后取一次时刻、复核身份，查原收据后才调用策略。Mutation包含快照、资源关联、affected_ids、versions、message，由核心统一写Operation/Resource/Receipt。禁止策略自开事务或页面直接写ORM，不修改既有P1保护。
- `library_core/queries.py`：query统一鉴权，在read的DEFERRED只读快照内执行注册策略并物化JSON，传入同一次instant/today。策略内部不得再次调用外层query或把事务跨到execute。
- `accounts/operator_context.py`及`forms.py`：显式操作者、服务端账号、标准UUID和expected_versions；保持身份/CSRF优先。
- `catalog/queries.py`：project_copy已支持current_loan_id，但copies尚未读取Loan。`students/policies.py`的loan_projection_source仍返回空，须在既有read快照中批量读取真实Loan事实。保留既有查询封套/字段与过滤语义。
- `catalog/views.py`及`students/views.py`：继承身份、保号错误和无DB重试思路；学生实现已有GET渲染错误边界、原查询恢复及实际失败表单提交测试，避免复制旧缺陷。
- `templates/catalog/receipt.html`及`catalog.views.receipt`：复用GET /requests/:request_id；成功结果合同不扩字段，新增loan_ids展示与借出入口。message可包含实际借出日和到期日，保存于原收据，避免成功页另查一次可变状态。

## 模型和写入合同

新增loans应用及初始迁移，Loan按TEAM-CONTRACT定义完整字段：copy/student PROTECT外键，borrowed_on/due_on日期，renew_count=0/1，status枚举ACTIVE/RETURNED/LOST/VOIDED，ended_at、return_condition、damage_note可空，version初始1。增加同册ACTIVE部分唯一、状态/续借次数/正版本及结束字段相容约束；RETURNED需GOOD/DAMAGED，破损需非空备注。保留旧迁移，不修改既有模型字段或删除历史。枚举/字段为后续故事共同基础，不注册后续命令。

Borrow.validate仅接受严格正整数copy_id/student_id，不接受bool、额外字段或日期；HTML适配器转换有界ASCII ID字符串，命令保留标准整数协议。资源存在性检查后，expected_versions须恰好为所选COPY/STUDENT两键；格式/集合错误INVALID_INPUT，值过期STALE_VERSION。先版本、后领域规则，禁止在POST重新查当前版本替换原预期值。

锁内两实体有效、册GOOD且无ACTIVE、学生所有ACTIVE少于2且无due_on<北京时间today。由identity.occurred_at计算today；新建ACTIVE、borrowed_on=today、due_on=today+14、renew_count=0，COPY/STUDENT版本各加1，Loan版本1，册况保持GOOD。拒绝分别按合同NOT_FOUND/COPY_UNAVAILABLE/LIMIT_REACHED/OVERDUE_BLOCKED，不另造错误码。

BORROW的before_fields={}；after_fields为`LOAN:<id>`到新Loan业务字段的对象，归属ID为整数、日期为ISO字符串、结束字段为null；不快照version、统计或未变更的整份COPY/STUDENT。关联COPY/STUDENT两条OperationResource；affected_ids与versions覆盖COPY/STUDENT/LOAN。所有状态、版本、日志和收据同事务，任何阶段失败全部回滚。未来E3识别该LOAN快照后置VOIDED，本轮不实现撤销。

## 最小页面与查询设计

采用无JavaScript的服务端三步GET选择：GET /loans显示图书选择；带copy_id时显示学生选择；带copy_id/student_id时显示最终确认。第一、二步分别只调用既有copies或students查询，使用已有过滤/分页，第二步链接及翻页保留所选copy_id；不要求用户手输内部ID。同一HTTP响应只展示一个查询的快照，不拼接两份独立快照后声称一致。

第三步新增只读`query('borrow_form', {copy_id,student_id}, account)`，一次read快照读取两个有效实体及其ACTIVE事实，返回`{as_of,today,copy,student,versions}`；copy/student沿用各自投影形状，versions恰两键。不存在或失效返回NOT_FOUND；参数未知/重复/格式错拒绝。此名称及返回值属于必要的内部增量合同，实施时先写入TEAM-CONTRACT，再同步调用方，不增加REST服务。

确认页显示书名/册号、学生姓名/班级/学号、当前资格及预计借期，POST /loans提交原ID/UUID/版本并显式选择管理员；最终日期以服务端办理日为准。实际日期写入成功message，303跳统一收据。失败不加载业务列表，不覆盖版本或UUID；暂时失败页固定原内容，提供原号收据查询和原样重试。资料变化须明确刷新/重新确认后再开独立提交，不把不确定成功请求换号。

2.1仅提供基本合同拒绝反馈，不实现2.2的专门资格解释页面或2.3～2.5命令，不铺完整历史/统计/借阅管理页面。导航及现有图书/学生页借阅状态从真实ACTIVE派生，删去“借阅尚未提供”等过时提示。

## 验证重点

覆盖epics.md七项AC：正常14天与北京时间跨日、同册竞争、两册/逾期/册况拒绝、争最后名额、幂等重放、全量故障回滚、身份及伪造日期。文件SQLite、独立连接及真实提交，不用内存锁。

普通旧表单竞态允许败者STALE_VERSION或BUSY，但这不能独自证明资格校验。另以新鲜版本测试真实领域拒绝，并增加有门控的两连接用例：第二请求在第一请求持锁时等待，预先给出第一提交后的共享资源版本；第一提交后第二进入领域检查，同册必须COPY_UNAVAILABLE，争第二名额必须LIMIT_REACHED。保存版本、起跑/获锁顺序、双响应和最终状态；验证部分唯一约束本身。

在Loan写入、COPY/STUDENT版本更新、Operation、Resource和Receipt各阶段注入故障，验证全部回滚；文件库锁/COMMIT失败保号重试。测试真实选择链接、分页保ID、确认版本、CSRF、实际失败表单重提、过期/退出访问保护、图书和学生投影联动、进程重启，以及含E1资料/审计的副本升级且源库不变。只迁移临时空库/副本，不操作演示库。

现有137项是前次实测基线，不作为本轮新结果。实施后运行依赖、Django、迁移漂移和全部测试，留实际证据；内置评审后保持review，待用户主项目人工验收才done。
