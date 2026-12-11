# 公共服务核心

本包提供审计、结构化资源关联、成功收据及事务边界。产品命令注册表默认为空，不提供业务页面、业务实体或后台。依赖已有 accounts 身份服务和 Django 数据库会话。

## 启动与核验

在仓库根目录使用 PowerShell：

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py test accounts library_core --verbosity 2
.venv\Scripts\python.exe manage.py migrate --database default
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

需要标准64位Python3.14.11；其他安装位置调整首行，不复用其他机器的venv。首次使用时显式运行`manage.py init_account`设置普通共用账号；如需实际操作者，按`manage.py init_operators --config 路径`导入1～2人的UTF-8 JSON数组，每人仅含name和student_no，初始化不覆盖旧密码或资料。密码只能在交互终端隐藏输入，不提交运行库或密钥。

仅 default 执行迁移。read 与 default 解析为同一绝对文件；read 使用 DEFERRED 和连接级 query_only，default 使用 IMMEDIATE，均 timeout=5，ATOMIC_REQUESTS=False。路由不自动切换模型的读写别名。认证及 session 仍写 default；业务查询必须显式使用 read。

测试主库为系统临时目录中的独立文件；read 镜像该文件。并发测试使用两个独立连接；文件迁移和重启测试另开临时目录与进程。`LIBRARY_DATABASE_PATH` 只供隔离测试或明确的数据副本验证覆盖，正常启动不要设置。测试不会迁移演示库。

## 命令接缝

`execute(command_name, payload, context)` 接收 JSON 对象及 `accounts.operator_context.OperatorContext`；账号必须来自服务器认证，每次操作显式指定操作者、标准小写带连字符 UUID、版本对象。返回字典固定为 `operation_id/request_id/affected_ids/versions/message`。错误抛出 `DomainError`；`as_dict()` 固定返回五个协议字段，HTTP 状态另取 `.status`。

产品应用在启动时向 `commands.COMMAND_POLICIES` 注册策略，键必须属于 Operation.Kind。策略实现：

- `validate(payload)` 仅校验基本格式，返回准备后的值，不读写业务状态。
- `apply(prepared, expected_versions, identity)` 在 default 已获写锁的事务中执行，返回 `Mutation`；实际资源存在性、精确版本集合、领域资格和状态/版本写入均由策略负责。不得提交、另开事务或跨到 read。

execute 在锁内取一次服务器时刻、重新查询账号和操作者，先核对成功收据及包含原输入的摘要，再调用 apply。成功状态、操作、资源关联、收据同事务提交。原输入保持空白；策略可另行规范化业务字段。快照只能包含本次改变的业务字段，不能含认证秘密或版本。资源实体是策略验证的多态正整数，数据库不会替策略检查实体存在。

Operation、OperationResource、RequestReceipt 使用 PROTECT 外键及唯一约束；应用模型接口禁止更新/删除审计数据。直接 SQL 不属于受支持业务入口。未知快照 schema_version 的恢复需要未来具体策略明确拒绝，本包不实现通用恢复功能。

失败后保留原请求号重试。同账号同号同内容返回原结果，异内容为409 IDEMPOTENCY_CONFLICT；503 BUSY 可重试；内部错误返回通用信息。HTML适配器负责登录跳转、CSRF及303，不应将异常原文或日志给用户。

## 查询接缝

`query(name, filters, authenticated_account)` 在 read 的显式事务中复查账号，取一次响应时刻，返回已物化 JSON 对象。内置 `request_receipt` 只接受 `request_id`，按账号隔离，返回 `as_of/request_id/result`；未提交或其他账号的收据返回404，仍应保留原请求号。

产品查询注册到 `queries.QUERY_POLICIES`，签名为 `(filters, account, instant, beijing_today)`，使用 `.using('read')` 读取并在事务内物化。策略负责过滤字段、分页和各自协议形状；不要返回 QuerySet、模型、日期对象或惰性值。输出时刻使用 ISO8601，页面显示固定UTC+08:00。不得在查询事务中写 session 或业务。

`serialization` 共用严格 JSON、UUID、版本键校验；拒绝 NaN/Infinity、重复 JSON 键、孤立代理字符和非法资源版本。隐藏域可使用 `versions_object` 解析 JSON；直接 execute 的 context 必须提供版本对象。

测试策略只作用于隔离库的 auth.Group，使用模拟资源ID验证事务机制，不注册生产策略，不证明真实业务实体存在性或任何产品验收。
