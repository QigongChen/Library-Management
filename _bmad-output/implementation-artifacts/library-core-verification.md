# 候选无关公共核心验证

2026-12-11；基线61f421db16e6a525643611cfba26407603b4cdc4。本记录只覆盖冻结前公共准备，不是产品故事验收。子代理未提交；全长冻结提交由父流程核对后记录。

已交付library_core三张审计/资源/收据表、初始迁移、execute策略壳、收据查询和query物化边界、严格JSON/UUID/版本格式、错误协议、同文件read DEFERRED/query_only配置及迁移路由。生产策略注册表为空；没有catalog、BookCopy、Student、Loan、UndoRecord、产品表单或过滤器。中立交接见library_core/README.md。

实际运行：Python3.14.11、Django5.2.20、SQLite3.50.4。

| 命令/检查 | 结果 |
| --- | --- |
| `.venv\Scripts\python.exe -m pip check` | No broken requirements found |
| `.venv\Scripts\python.exe manage.py check` | 0 issues |
| `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run` | No changes detected |
| `.venv\Scripts\python.exe manage.py test accounts library_core --verbosity 1` | 最终62项全通过，33.303s；43项既有回归+19项核心 |
| 临时空文件全迁移及新进程持久化 | 通过 |
| 构造1.2 schema→备份→副本升级 | 通过；保留失效候选007，源库无核心表 |
| 真实现有1.2库只读backup至临时副本→migrate | 通过；账号/候选/session逐行相等，新审计表为空；源数据库前后SHA256相等；未输出密码/会话内容 |

核心测试临时注入REPAIR种类策略，仅对隔离库auth.Group写标记，资源ID为模拟输出，不注册产品假命令，不声称实体存在性集成。双独立连接、同文件并发不同UUID得到一成功/一409重复，状态/操作/资源/收据各1；同UUID同内容两次返回同结果。独立IMMEDIATE持锁约5秒得到503 BUSY，可原号重试。状态后操作前、操作后资源前、收据前注入故障四项均回滚，原号重试成功。无关IntegrityError为INTERNAL_ERROR，不伪装业务重复。

锁内取时刻时第二连接无法获写锁；一次时钟、账号/操作者锁内复查、快照、原字符串摘要、跨账号收据隔离受测。read写入失败；读响应计数后并发写者已持IMMEDIATE锁但提交等待，明细与总数保持同快照；退出后写者提交。返回对象不触发新查询，惰性QuerySet被拒。严格JSON、格式、结构化DB约束和审计追加限制受测。

首轮测试夹具问题已修：Windows sqlite上下文管理器不自动close，补显式关闭；原AuthenticationTests关闭静态FileResponse时会关闭TestCase外层文件事务连接，改为TransactionTestCase逐测建账号，全部43项原断言保留。旧内存库close无效曾掩盖该夹具问题。迁移生成成功；Django尝试启动本机black遭遇WinError5，未运行格式器。

剩余：父流程独立核查并冻结公共提交后再实施X；真实业务策略/页面/实体并发、逐AC、三路内置评审及人工验收尚未执行。多态资源存在性由具体策略负责，无实体外键；未来快照恢复及真实借阅来源未实现。其他机器/离线运行未测。
