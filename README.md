# 班级图书角

当前实现 Story 1.1 登录/退出、Story 1.2 管理员候选及身份快照，以及候选无关的公共审计、事务、幂等收据和只读查询核心。首页只展示登录状态；书目、学生、借还、撤销及统计尚未实现。无 Django 管理后台或候选管理页面。

## Windows 冷启动

在仓库根目录使用 PowerShell。需要标准版 Python **3.14.11**，其 SQLite 至少 **3.31.0**。以下解释器路径是本机安装位置；其他机器按安装位置调整第一行。

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py migrate --database default
.venv\Scripts\python.exe manage.py init_account
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

打开 <http://127.0.0.1:8000/login>。`init_account` 在终端询问账号名，两次隐藏输入密码并执行密码强度校验。账号是普通账号；相同账号重试时不询问或重置密码。密码不放在命令参数、仓库或 README 中。安装工具若已具备 uv，可用 `uv pip install --python .venv/Scripts/python.exe -r requirements.txt` 替代上述安装步骤，依赖仍只来自根文件。

按 Ctrl+C 停止服务，然后执行同一 `runserver` 命令。未过期会话继续有效；退出后原 cookie 不能恢复会话。默认会话有效期为8小时。`DEBUG=False`，仅接受本机 Host，样式文件通过固定路径本地提供，无 CDN。默认 runserver 同样绑定127.0.0.1；保持显式本机绑定。

## 本地数据与验证

首次加载设置会在忽略的 `.local/secret_key` 保存随机配置密钥，SQLite 绝对路径为仓库下 `.local/db.sqlite3`。保留这两个文件才能保留账号及未过期会话；密钥更换会使现有会话失效。不要把它们提交版本库。此启动方式供本机 HTTP 演示；跨主机 HTTPS 部署不在本故事范围。

```powershell
.venv\Scripts\python.exe manage.py test accounts library_core --verbosity 2
```

测试包括真实 CSRF、外站 next、错误/空凭据、过期会话、退出 cookie 重放及初始化幂等。一般测试使用独立测试库；重启测试另建临时文件库，启动并真正停止三个服务进程，通过 HTTP 验证两次重启。`LIBRARY_DATABASE_PATH` 仅供该隔离测试覆盖文件路径；正常演示不要设置。测试不会创建演示账号。测试临时账号和密码只在隔离库中使用。

## 实际管理员候选初始化（Story 1.2）

先执行 `migrate`，再将以下模拟配置保存为 `.local/operators.demo.json`（UTF-8 JSON）。候选是共用账号下每次操作的身份声明，不是登录账号。

```json
[
  {"name": "模拟管理员甲", "student_no": "007"},
  {"name": "模拟管理员乙", "student_no": "008"}
]
```

```powershell
.venv\Scripts\python.exe manage.py init_operators --config .local/operators.demo.json
.venv\Scripts\python.exe manage.py init_operators --config .local/operators.demo.json
.venv\Scripts\python.exe manage.py test accounts.tests.test_operators accounts.tests.test_operator_context --verbosity 2
```

首次输出新增2人，重试新增0人。配置只接受1～2人、每人只能含字符串 `name` 和 `student_no`；去除首尾空白，姓名最多100字符、学号最多32字符，保留前导零。重复学号、空白/超长值、未知字段、与旧姓名冲突，或现存与新增合计超过2人（含停用）都会整批拒绝。重试不会重置账号密码、覆盖旧资料或恢复停用状态。

最后的测试命令包括测试专用表单的真实字段渲染/提交、CSRF、注销、同会话双窗口和身份快照。测试替身没有注册生产URL，也没有写入真实业务日志。`OperatorFileDatabaseTests` 另开子进程，在临时文件空库中迁移、初始化和重试，确认保留停用状态和账号密码；不使用演示库，也不据此声称完成并发验收。

## B / C 接口交接

B 串行集成 `requirements.txt`、`config/settings.py`、`config/urls.py` 和后续迁移；本故事增加 `accounts/0001_initial`，只建 Operator 表。C 继承 `templates/base.html`，复用受保护首页和 CSRF 退出表单。

页面账号来自服务端 `request.user`。后续服务在任何业务读写前调用 `accounts.guards.require_authenticated_account(request.user)`；失败抛 `AuthenticationRequired`（`AUTH_REQUIRED`）。匿名页面跳转 `/login?next=...`。

A/C 的业务表单可继承 `accounts.forms.OperatorSelectionForm`，在带 `{% csrf_token %}` 的 POST 表单中包含 `{% include "accounts/_operator_field.html" %}`。只展示有效候选，标签为姓名和学号，初始值为空。每次提交重新选择；不要把选择放进session、全局变量或从其他窗口恢复。

解析请求时先调用 `build_operator_context(request, request_id=已解析请求号, expected_versions=已解析版本字典)`（来自 `accounts.operator_context`）。该函数先鉴权，再校验当前 POST 中唯一且有效的 `operator_id`；失败抛 `OperatorRequired`（`OPERATOR_REQUIRED`），提供 `field_errors`、`retryable`、`blocking_operation_ids`。表单中的账号、姓名、学号、时间均不参与身份快照。上下文包含服务端账号、显式ID、请求号及只读版本副本。

B 在1.3实现 `execute(command_name, payload, context)`，A/C 将 `OperatorContext` 作为第三参数直接传入，其中包含account、operator_id、request_id及expected_versions。B的execute先鉴权，进入default IMMEDIATE短事务、获得写锁后取一次 `accounts.clock.server_now()`，用该时刻调用 `snapshot_identity(context, server_time=instant)`，再与业务变更、Operation和成功收据同事务提交。快照函数在default重新查询有效账号和候选，返回冻结的 `account_id/operator_id/operator_name/operator_student_no/occurred_at` 值；不得传入浏览器提供的时间或把模型作为历史快照。`beijing_time(instant)` 固定UTC+08:00展示，存储时间为UTC aware。请求边界的预检查不能代替锁内复查。

以上是1.2的身份接缝背景。当前公共准备已提供 `library_core.commands.execute`、`library_core.queries.query` 与三张审计表，生产命令注册表为空，无业务提交路由。中立运行说明及实际策略接缝见 [公共核心说明](library_core/README.md)。产品策略及页面在公共基础冻结后另行集成验证。

实际验证与验收边界见 [Story 1.1 验证记录](_bmad-output/implementation-artifacts/story-1-1-verification.md)。人工验收前故事不标 done。

Story 1.2 的逐AC结果和人工验收步骤见 [Story 1.2 验证记录](_bmad-output/implementation-artifacts/story-1-2-verification.md)。

## 常见启动问题

- 端口占用：先停止已运行服务，或改为 `127.0.0.1:8001` 并使用对应地址。
- 提示缺表：使用同一 `.venv` 解释器运行上述 migrate；不要手工改库。
- 解释器或安装失败：核对 ` .venv\Scripts\python.exe --version` 为3.14.11；当前全局 Anaconda 3.9不能替代它。旧 pip 若遇代理错误，可使用上面的 uv 安装命令。
- 终端不能隐藏密码：初始化会明确拒绝，请在普通交互式 PowerShell 重试；不要把密码写进脚本或命令参数。
- 锁竞争或路径权限错误：停止重复服务、检查目录可写后重试。首次生成密钥时串行启动；不要同时在新目录启动多个进程。
- 停服备份：确认服务已停止后复制 `.local` 到安全目录。恢复前先保留当前副本，再恢复原库及原密钥；不要只换密钥或直接SQL修补。

Story 1.1 的19项回归保留；accounts共43项，公共核心新增19项测试，合计62项通过。证据见 [公共核心验证记录](_bmad-output/implementation-artifacts/library-core-verification.md)。其他两台开发机、评审机和离线安装尚未实测。
