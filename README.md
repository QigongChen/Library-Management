# 班级图书角

当前实现 Story 1.1：共用账号登录、退出及受保护首页。首页只展示登录状态。操作者、书目、学生、借还、撤销及统计由后续故事实现。无 Django 管理后台。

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
.venv\Scripts\python.exe manage.py test accounts --verbosity 2
```

测试包括真实 CSRF、外站 next、错误/空凭据、过期会话、退出 cookie 重放及初始化幂等。一般测试使用独立测试库；重启测试另建临时文件库，启动并真正停止三个服务进程，通过 HTTP 验证两次重启。`LIBRARY_DATABASE_PATH` 仅供该隔离测试覆盖文件路径；正常演示不要设置。测试不会创建演示账号。测试临时账号和密码只在隔离库中使用。

## B / C 接口交接

B 串行集成 `requirements.txt`、`config/settings.py`、`config/urls.py` 和后续迁移；当前仅有 Django 自带认证/会话迁移。C 继承 `templates/base.html`，复用受保护首页和 CSRF 退出表单。

页面账号来自服务端 `request.user`。后续服务在任何业务读写前调用 `accounts.guards.require_authenticated_account(request.user)`；成功返回账号，失败抛 `AuthenticationRequired`，其 `code='AUTH_REQUIRED'`，并提供合同错误字段。调用方必须传 Django 已解析的账号，不能把表单 account_id 当成认证结果。页面匿名访问跳转 `/login?next=...`。`execute`、`query` 及 Operator 在后续故事首次使用时实现，不预建空接口。

实际验证与验收边界见 [Story 1.1 验证记录](_bmad-output/implementation-artifacts/story-1-1-verification.md)。人工验收前故事不标 done。

## 常见启动问题

- 端口占用：先停止已运行服务，或改为 `127.0.0.1:8001` 并使用对应地址。
- 提示缺表：使用同一 `.venv` 解释器运行上述 migrate；不要手工改库。
- 解释器或安装失败：核对 ` .venv\Scripts\python.exe --version` 为3.14.11；当前全局 Anaconda 3.9不能替代它。旧 pip 若遇代理错误，可使用上面的 uv 安装命令。
- 终端不能隐藏密码：初始化会明确拒绝，请在普通交互式 PowerShell 重试；不要把密码写进脚本或命令参数。
- 锁竞争或路径权限错误：停止重复服务、检查目录可写后重试。首次生成密钥时串行启动；不要同时在新目录启动多个进程。
- 停服备份：确认服务已停止后复制 `.local` 到安全目录。恢复前先保留当前副本，再恢复原库及原密钥；不要只换密钥或直接SQL修补。

本机最终自动验证为19项通过，内置评审已完成；人工步骤见验证记录。其他两台开发机、评审机和离线安装尚未实测。
