# 独立接缝与对抗审查

审查日期：2026-12-09。对象：仓库根architecture.md、ARCHITECTURE-SPINE.md、TEAM-CONTRACT.md、DELIVERY-RISKS.md，以及PRD FR-12和NFR-1至4。仅审查设计，未运行实现或业务测试。

判定：**经父代理两轮修订复核，两个高优先级接缝及一项中优先级重登入口均已补齐；可交团队审议，尚非实施批准。** Q2保守依赖与Q4纠错边界均明确待团队接受，没有被伪装成PRD已确认要求。统一写服务、不可变原始Operation、UndoRecord唯一指向、字段级恢复和事务后校验共同覆盖主要撤销风险。未发现必须删减FR-12才能成立的结构问题。

## 修订复核结果

- H1已关闭：主干AD-6及TEAM-CONTRACT已固定default/read别名同文件、各自事务模式、read的query_only、显式using、事务内物化、禁止全局读路由及迁移/session约束。
- H2已关闭：TEAM-CONTRACT已固定版本字典、affected_ids、field_errors及blocking_operation_ids形状，增加各query的过滤条件及最小DTO，满足避免两个页面开发者各造字段的目的。
- M1已关闭：新增受保护registration_preview，以业务键精确取得含失效记录的原内部ID及当前versions，并要求POST重查引用与版本，补上重登请求可构造的路径。完整BORROW协议示例也已增加。低优先级文字收尾：把registration_preview补入查询名称总表，并将“失效资料只在history中返回”统一成“仅history及registration_preview返回”，避免与随后明确的预览例外表述冲突。

以下保留首次发现及最小修复说明，供过程追踪；H1/H2不再算未解决发现。

## H1：DEFERRED读快照未固定到Django连接与结果物化边界

位置：TEAM-CONTRACT“查询合同”（原第89行），主干AD-2/AD-6。

两个合规实现仍可能分叉：B按全局IMMEDIATE设置提供一个查询上下文；C为遵守“显式DEFERRED只读事务”手工BEGIN，或B另开SQLite连接而C仍用默认ORM连接。前者可能与Django事务状态冲突，后者无法保证同一响应的多个ORM查询处于指定快照。即使连接选择正确，返回惰性QuerySet并在模板渲染时才求值，也会在事务结束后读出不同状态。

最小修复：约定default为IMMEDIATE命令连接，read为DEFERRED查询连接，两别名指向相同解析绝对DB路径。query封装`transaction.atomic(using='read')`，其所有ORM显式`.using('read')`且退出前完全物化。execute的全部资格读取与写入只能走default，不可用把所有读取全局路由到read的router。迁移、认证session及初始化只走default；read可通过连接配置query_only防误写。禁止视图手写BEGIN，禁止跨别名混用同一业务事务。测试配置需确保两个别名仍指向同一文件。

另一可行取舍是整响应使用统一IMMEDIATE事务，但需删去“DEFERRED只读”承诺并接受增加写锁竞争；不能让各开发者自行在两种机制中选择。

验证：在查询得到统计与明细之间安排另一个连接尝试提交；响应内全部值取同一快照。确认模板渲染阶段不再触发数据库查询，并确保命令内资格读取确实处于default写事务。

## H2：接口资源版本与查询项的具体形状仍可产生双端不兼容

位置：TEAM-CONTRACT“命令及适配入口”与“查询合同”（原第36–51、87行）。

反例一：B接受`expected_versions={"COPY:1":2,"STUDENT:7":3}`；A发送`expected_versions={"copy":{"id":1,"version":2},"student":{"id":7,"version":3}}`。两者都提交了表格要求的资源版本，也都遵守snake_case，却无法联调。

反例二：B的copies查询返回`is_available`和`unavailable_reason`，A按`available`和`reason`实现页面；C需要把借阅结果中的copy/student版本传入撤销请求，但B只在Loan对象顶层返回version。两方均未违反目前items未展开的合同。

最小修复：固定expected_versions、versions、affected_ids的同一资源表示法，给一个完整BORROW请求与结果例子；列出各query最小必须返回的字段，特别COPY/STUDENT/LOAN的当前版本、可借原因、撤销目标及阻断ID；列出受支持过滤字段和分页字段的所在层级。无需扩张为独立API服务或完整OpenAPI。

验证：让A/C只依合同构造请求和页面示例，由B核对真实DTO；服务返回普通已物化字典，模板不直接访问ORM私有形状。

## M1：同业务键重登的版本取得路径未闭合

位置：TEAM-CONTRACT资料重登规则和REGISTER_*接口（原第28、40–41行）。

建档重登要求提交旧COPY/STUDENT版本，但普通列表排除了is_effective=false资料，REGISTER_*又只有业务号与普通字段。A可能在遇到重复号时直接重发创建，B则要求原资源版本，形成无法完成的纠错流程。

最小修复：Q4若被接受，在历史或专门的重登预览查询中返回原内部ID及当前版本；普通登记若命中失效键，必须转为明确的重登确认，显示历史与当前输入，再携版本提交。不能默默复活，也不能要求管理员猜内部ID。此为设计补全，不是在未接受Q4前提前实施。

## 已检查且未发现结构矛盾的重点

- SQLite真实写事务前取得写资格，再读同册和学生ACTIVE集合，能防同册及跨册两册额度竞争；部分唯一索引是第二防线，不能替代事务内学生校验。
- 资源保守依赖将同册或同学生的后续有效操作全部作为阻断，UNDO不参与依赖阻断，故可沿原链逐条往前撤销，不会被自己刚追加的UNDO永远卡住。
- 当前方案明确不自动级联，单步成功的撤销不会因后来另一条撤销失败而被自动恢复，与逐条人工操作含义相容。
- 恢复归还/遗失允许产生今天的当前逾期，同时检查额度和册况，没有错误地把“今天无逾期”当作恢复旧借阅的前置条件。
- 快照只恢复本次修改的业务字段，版本递增不回滚；不存在Student额度计数器需要逆向加减，减少快照覆盖无关状态的风险。
- 幂等收据在版本核对之前读取，并且撤销后仍保留原收据，能避免旧请求重发意外使原操作再次生效。
- Q2保守策略可能多阻断正确业务、Q4不撤销撤销及同键重登均显式待定，风险文档已要求团队取舍，不属于静默缩减已确认范围。

未执行运行时验证；H1/H2/M1的关闭表示合同文字接缝已修复，不代表数据库、接口或NFR测试已通过。原始发现保留供真实修订过程追踪。
