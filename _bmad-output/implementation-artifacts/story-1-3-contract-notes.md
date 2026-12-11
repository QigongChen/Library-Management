# Story 1.3 实施伴随约定（待规格批准）

这些是既有TEAM-CONTRACT在首次业务写入的具体落点，不新增产品范围。优先级仍为PRD、架构、TEAM-CONTRACT；若实现发现冲突须回报并同步，不自行改合同。

## 现状及阶段

规划检查基线：`61f421db16e6a525643611cfba26407603b4cdc4`，工作树干净。1.1/1.2均done；1.3/1.4为backlog。本次基线复跑43项通过（17.643s）、依赖与Django系统检查通过。没有执行1.3测试或应用迁移；不得把基线结果写成新功能通过。

真实共用账号、候选及密钥保留，演示库不用于并发/故障测试。新增迁移先在临时文件空库和已有1.2库副本上核验；不复制用户密码到报告。

若选择正式保留X/Y候选：先交付候选无关公共核心，再冻结提交，再实现X特有代码。公共核心阶段没有BookCopy/Student表、册/学生建档策略、表单或过滤器；可用仅测试注册的策略验证事务壳，不注册产品假命令。这样能向两个候选提供相同代码，避免1.3承担基础成本、1.4直接复用。公共技术准备仍属于本故事依赖任务，不另凑用户故事。

## 数据及服务

`library_core`由B统一集成Operation、OperationResource、RequestReceipt及其迁移。字段、枚举、PROTECT和唯一键照TEAM-CONTRACT；Operation schema_version=1；RequestReceipt限定账号+请求号唯一及操作一对一；资源三元组唯一。resource_id为结构化正整数，当前COPY由同事务创建后关联，由服务验证存在；不能声称多态ID受数据库实体外键保护。

`catalog.BookCopy`含id、copy_code(64，全历史唯一)、title(200)、author(100)、condition(GOOD/DAMAGED/LOST)、is_effective、version。数据库约束册况及正版本，新建GOOD/true/1。只追加操作，不提供修改/删除审计入口或Django业务后台。保留未来枚举不等于实现未来命令。

`execute(command_name,payload,context)`只接收已认证账号、显式operator_id、标准带连字符UUID字符串、资源版本对象。外层鉴权/基础格式，default IMMEDIATE获得写锁后取一次时刻，调用1.2快照函数复查账号/身份；按合同先已有成功收据及摘要、再资源/版本/领域规则。同账号同UUID同摘要返回旧CommandResult，不再写业务。摘要含命令、原payload、operator_id和expected_versions；对象键序归一，字符串内容不trim后混同，因此同UUID改空白也冲突。账号隔离通过收据唯一键保证，不在摘要加入会随资料变化的身份姓名。

本故事REGISTER_COPY仅接受copy_code/title/author，按合同trim且保留前导零，首次expected_versions必须为空。重复业务号（含已失效旧键）用409 INVALID_INPUT并带copy_code字段错误，区别于基本格式400；不新增未约定错误码。same_entity_ack/重登/UNDO均不在本故事实现，不凭相同键复活旧实体。

Operation的input保存原有效结构输入；before_fields={}，after_fields按COPY:id映射本次新建业务字段（册号、书名、作者、册况、有效性），不含version或认证秘密。快照版本使用Operation.schema_version；公开CommandResult不加schema_version等私有字段。JSON统一strict UTF-8、sort_keys、禁NaN，不能接受孤立代理字符、无效数字或任意未知字段。

新册、Operation、OperationResource、RequestReceipt一个事务提交。收据返回合同五字段及affected_ids三个数组、versions={'COPY:id':1}。捕获IntegrityError/OperationalError应在atomic外处理，提交失败也不显示成功；BUSY为503且retryable=true，其余内部错误不展示SQL。与同号冲突相关错误映射须可测试，不把所有IntegrityError都伪装成重复册号。

## 只读与页面

`query(name,filters,authenticated_account)`本次仅copies/request_receipt；每响应一个as_of/today，read DEFERRED事务内计数、分页并物化，禁止惰性QuerySet出事务。read与default同一绝对文件、query_only=ON；路由仅阻止read迁移，不将写事务内资格读送到read。认证/session写default，不在只读事务中保存会话。

copies只接受copy_code/title/page/page_size；精确册号、书名子串AND匹配，id降序，默认20最大100，正页码，未知过滤字段400；响应键、原因顺序照合同。字段格式及JSON版本解析放在共享边界，服务直接调用也拒绝非法输入。

没有Loan的当前阶段，生产查询无在借来源，current_loan_id为null；真实BookCopy夹具可验证GOOD/DAMAGED/LOST及失效排除。可抽纯投影函数以测试用active-loan映射验证ON_LOAN形状/原因顺序，但不能宣称已集成真实借阅查询；E2新增Loan时必须接入统一投影并复验。不为夹具增加假Loan表、占用副本字段或借阅产品入口。

GET/POST /copies与GET /requests/:request_id均服务端保护，直接execute/query先鉴权。表单每次显式选择操作者，含CSRF、request_id及expected_versions JSON隐藏域。成功303到受保护收据；查询收据按当前账号隔离，未提交或他账号收据404，仍不能据此换新请求号重试。失败不额外查询并回显业务列表；刷新恢复表单前应保留原请求号，只有用户开始独立新登记才生成新号。

## 证据及交接

用临时文件库、独立连接同步提交同册不同UUID，恰一创建；同UUID同内容返回同收据；保存两个响应和四表最终计数。另用独立持锁者验证5秒超时与BUSY。注入状态后、操作前、收据前故障，确认全回滚并可用原号再试。测试读连接不能写、两个别名同文件、同响应明细/总数一致且事务外不查询。

更新原accounts测试的/copies匿名404断言为新入口的登录拒绝，保留其余未实现路径404。保留43项已验收回归的语义，不修改预期去迁就缺陷。验证成功后停review等待用户人工测试登记/重复/空白/筛选/退出/重启；课程审批和多机/离线能力分别记录。

B接管共享模型迁移、execute/query、序列化及事务；A负责册表单、列表、身份字段及启动说明；C后续调用相同服务、复用收据/错误/快照，不另造学生写入口。没有实施1.4、E2、E3或E4。
