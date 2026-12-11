# Story 1.1 环境与开工检查

> 以下为环境准备阶段的历史记录。随后用户明确确认课程M1/M2已通过、批准规格并允许实施；该授权替代下文“暂不写代码”的旧限制。当前实现、19项测试及内置评审已完成，等待人工验收，详见同目录 story-1-1-verification.md。

检查日期：北京时间 2026-12-11。基线提交：`8d1c8ed9db2892bbbc5da32bfa19d7b238fcebd6`。

## uv 修复

原环境找不到 uv；Python 3.9.7 附带 pip 21.2.4 联网安装发生代理兼容错误 `ValueError: check_hostname requires server_hostname`。改用 PowerShell 从 PyPI 官方 JSON 元数据取得 Windows x64 wheel，再本地安装：

```powershell
$package = Invoke-RestMethod 'https://pypi.org/pypi/uv/json'
$wheel = $package.urls | Where-Object { $_.filename -match 'win_amd64.whl$' } | Select-Object -First 1
$wheelPath = Join-Path $env:TEMP $wheel.filename
Invoke-WebRequest $wheel.url -OutFile $wheelPath
python -m pip install --user --no-index $wheelPath
```

安装结果为 uv 0.13.14。可执行文件：`C:\Users\ycqg\AppData\Roaming\Python\Python39\Scripts\uv.exe`。已加入用户 PATH；为使继承旧环境的 Codex PowerShell 立即可用，在 `C:\Users\ycqg\Documents\PowerShell\profile.ps1` 增加存在性检查及防重复 PATH 补充。未改执行策略、系统 PATH 或默认 Python。

在之后独立启动的 PowerShell 中执行 `uv --version` 和 `Get-Command uv`，均成功识别上述文件。版本输出：

```text
uv 0.13.14 (4cfccfead 2026-12-10 x86_64-pc-windows-msvc)
```

bmad-build 渲染命令本轮重新执行一次，退出码0，返回可读的快照 workflow.md；已按工作流进行规划调查，尚未进入实施。

## 目标运行环境

`uv python install 3.14.11` 返回 `No download found`，因此改用 Python 官网标准 Windows x64 安装程序。安装前 SHA256 与官网一致：`6151191bc5710e215e92edd214056313415330105e563c8028b78054539dabae`。用户级安装退出码0，保留 Anaconda 默认解释器。

实际目标解释器：`C:\Users\ycqg\AppData\Local\Programs\Python\Python314\python.exe`。在临时目录 `D:\Temp\library-story11-envcheck` 创建 venv，仅安装验证依赖，不建立 Django 项目。

实际执行：

```powershell
& 'C:\Users\ycqg\AppData\Local\Programs\Python\Python314\python.exe' -m venv 'D:\Temp\library-story11-envcheck'
uv pip install --python 'D:\Temp\library-story11-envcheck\Scripts\python.exe' 'Django==5.2.20'
uv pip check --python 'D:\Temp\library-story11-envcheck\Scripts\python.exe'
& 'D:\Temp\library-story11-envcheck\Scripts\python.exe' -m pip check
& 'D:\Temp\library-story11-envcheck\Scripts\python.exe' -c "import sys,sqlite3,django; print(sys.version); print(django.get_version()); print(sqlite3.sqlite_version)"
```

| 检查 | 实际结果 |
| --- | --- |
| Python | 3.14.11，标准64位 CPython |
| Django | 5.2.20 |
| SQLite | 3.50.4，满足≥3.31 |
| uv pip check | All installed packages are compatible |
| python -m pip check | No broken requirements found. |
| 解析的应用依赖 | asgiref 3.13.0、Django 5.2.20、sqlparse 0.6.1、tzdata 2026.6 |

临时 venv 另含 pip 26.3（安装工具）。依赖结果为本次 Windows 环境候选，尚未生成根 requirements.txt，也没有三机复核。缓存跨磁盘硬链接失败后已自动改为复制，安装成功。

版本来源：[uv 安装说明](https://github.com/astral-sh/uv)、[Python 3.14.11](https://www.python.org/downloads/release/python-31411/)、[Django 5.2.20 元数据](https://pypi.org/pypi/Django/5.2.20/json)。

## 开工结论与真实状态

| 项目 | 状态 |
| --- | --- |
| BMAD 规划检查 | 既有 implementation-readiness.md 记录 PASS，仅限 implementation-planning |
| 课程 M1/M2 | 用户本轮明确确认尚未通过 |
| 本轮授权 | 只完成环境与 Story 1.1 实施规格，暂不写应用代码 |
| 本机栈兼容性 | 已安装、导入及依赖检查通过；不代表应用运行通过 |
| 三机、评审机、实名及工时 | 尚未提供/核验，不复制本机结果 |
| Story 1.1 | backlog；规格 draft，待评审批准与门禁解除 |
| 应用启动、初始化、登录退出验收 | 未执行；无 manage.py，当前不能提供实际应用启动命令 |

未创建业务库、迁移、账号、应用代码，也未测试任何 AC。实施规格中的启动及测试命令均为未来计划。M1/M2通过、团队开工及环境资料核实后，再按工作流批准规格并实施；不能把本环境检查当作课程审批或故事完成证明。

## B/C 后续交接

当前可交接的是 `spec-1-1-shared-account-login.md`、本检查记录和既有 TEAM-CONTRACT；尚无已实现公共文件/接口。

| 拟交付接缝 | B | C |
| --- | --- | --- |
| requirements.txt、config/settings.py、config/urls.py | 串行集成依赖、认证配置及后续迁移 | 按统一入口安装并复验 |
| accounts/guards.py、Django request.user | 在后续 execute/query 内鉴权，账号来自服务端 | 页面复用认证，禁止用表单account_id授权 |
| templates/base.html、受保护首页 | 提供服务对接需求 | 继承模板；四统计留给4.2 |
| 初始化命令与会话数据库 | 核对幂等、迁移和持久配置 | 复验冷启动与退出失效 |

后续 `execute(command_name,payload,context)`、`query(name,filters,authenticated_account)` 及业务数据形状以 TEAM-CONTRACT 为准，随首次使用的故事引入。Operator 属于1.2，其他业务模型亦不提前建立。首个共享迁移未实现/验证前，不宣称已具备并行集成基础。
