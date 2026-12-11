# Story 1.1 实施与验证记录

日期：2026-12-11。范围以 `spec-1-1-shared-account-login.md` 为准，基线提交 `8d1c8ed9db2892bbbc5da32bfa19d7b238fcebd6`。实现、自动验证和内置评审完成，随后用户确认已手动验收，Story 1.1现为done。课程 M1/M2 按用户明确声明记录为已通过，与 BMAD 规划 PASS 分开；未独立审核外部审批凭据。

## 实现结果

使用 Django 5.2.20 官方 `startproject config .`、`startapp accounts` 生成脚手架。自带可选 black 格式化器在沙箱内发生 WinError5，脚手架文件正常生成，未增加格式化依赖。

根依赖文件精确固定 Django、asgiref、sqlparse、tzdata。新增 DEBUG=False 的本机配置、忽略的持久密钥及绝对路径文件库、数据库会话、CSRF、认证守卫、交互初始化、中文模板和本地 CSS。认证不写业务 Operation；无后台和业务模型。Operator、execute/query、统计等仍属后续故事。

## 实际执行

| 检查 | 结果 |
| --- | --- |
| `.venv` 从根 requirements.txt 安装 | 成功；网络安装在授权沙箱外完成 |
| `.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| `.venv\Scripts\python.exe manage.py check` | `System check identified no issues (0 silenced).` |
| `.venv\Scripts\python.exe manage.py migrate --database default` | auth、contenttypes、sessions 共15个迁移成功；无业务迁移 |
| `.venv\Scripts\python.exe manage.py test accounts --verbosity 1` | 14 tests，14.410s，OK；测试库已销毁 |
| 实际运行栈 | Python 3.14.11 标准64位、Django 5.2.20、SQLite 3.50.4 |
| 独立 runserver 命令 | `127.0.0.1:8000 --noreload` 实际启动并停止；可访问性由临时文件库 HTTP 测试另行证实 |

首次整套测试为13项通过、重启测试子进程启动失败。当时未采集启动日志，无法确定退出原因。为该测试增加临时日志及启动错误诊断后，单项重跑通过，随后整套14项通过；不把首次失败记为通过。

`init_account` 的正常创建、隐藏输入调用、密码哈希、普通权限、错误拒绝及重试保留旧密码由测试实际调用命令验证，终端输入通过 mock 注入。重启测试也在独立进程中调用该命令。未为演示库预建账号；由人工在真实终端执行 README 的交互命令选择账号和密码，完成隐藏输入的人工作业验收。

## AC 与证据

| AC | 已执行证据 |
| --- | --- |
| AC-1.1.1 | 正确凭据建立关联账号会话，轮换登录前 session key，进入受保护首页；守卫返回同一账号 |
| AC-1.1.2 | 已知错误、未知、空账号/密码拒绝，无认证会话，无密码回显；已知/未知及停用账号使用统一错误 |
| AC-1.1.3 | 匿名、伪造、过期及退出重放 cookie 页面跳登录；同一 request.user 的直接守卫抛 AUTH_REQUIRED；无业务入口或业务读写 |
| AC-1.1.4 | enforce_csrf_checks=True：缺失/伪造 CSRF 为403，GET退出405，合法POST退出并删除数据库会话；首页禁缓存 |
| AC-1.1.5 | 临时 SQLite 文件库、同一持久配置密钥，通过真实 HTTP 登录；停止进程再启动仍已登录；退出，再次停止/启动，重放原cookie仍跳登录 |

外站、协议相对和反斜杠 next 被拒，本地 next 正常；登录POST同样实测 CSRF。后台及未实现业务路径404，本地CSS可读取。

## 隔离与交接

常规测试使用 Django 自动测试库。重启测试另建临时目录文件库，以 `LIBRARY_DATABASE_PATH` 显式传入3个独立服务进程，进程结束后清理。未用内存库推断重启持久性，未触碰演示账号，不引入任何业务测试结论。

B 串行接管依赖、共享配置和后续迁移；C 继承 base 模板及首页，复用 request.user 和 `require_authenticated_account`。后续服务先鉴权再读取业务，遵守 TEAM-CONTRACT，不接受表单 account_id 作为认证。仅本机环境验证，其他开发机/评审机尚未复核。完整可复制冷启动步骤见根 README。

## 内置评审与最终复验

三个独立评审视角已完成：缺陷检查、边界检查、验证遗漏检查。首次共享临时diff不可见，改为仓库忽略目录的同内容副本后重新完成审查；此前空结果不计为评审通过。所有13条发现逐条记录于规格 Review Triage Log。

已修正退出 next 自指500、无法隐藏输入时的密码回退、Unicode等价账号幂等、锁内密码哈希、非根目录重启测试，并新增提交实际模板退出表单的测试。原14项测试父代理独立复跑通过（14.425s）；修正后父代理执行 `manage.py test accounts --verbosity 2`，**19项全部通过，16.047s，无跳过**。依赖检查、系统检查、`makemigrations --check --dry-run`（No changes detected）、重复迁移（No migrations to apply）及 `git diff --check` 均通过。

保留两项低影响局限：同时首次启动多个进程时密钥创建存在短暂空文件窗口，要求先串行完成首次启动；测试临时数据库隔离，但使用项目持久密钥，不宣称独立验证密钥生成。没有延期的中高风险缺陷。人工验收仍待真实终端初始化和浏览器操作。

## 人工验收步骤

1. 按根 README 在真实 PowerShell 执行 migrate、init_account。输入自选账号及强密码，确认密码不回显；重复同账号初始化，确认提示未修改，不再询问密码。
2. 启动 `runserver 127.0.0.1:8000 --noreload`，无痕窗口打开根路径，预期跳到登录页；错误、未知和空凭据不能登录，页面不回显密码。
3. 正确登录，预期显示“已登录”和当前共用账号，无业务统计。
4. 保留浏览器，Ctrl+C停止服务并用同一命令重启，刷新首页，未过期会话仍有效。
5. 点击“退出登录”，预期回登录页。直接打开根路径或刷新不得看到账号；再停止/启动服务，仍不得恢复已退出会话。
6. 地址栏打开 `/logout`，预期405。缺失/伪造CSRF的POST返回403已自动验证，可用浏览器开发者工具Network重发退出请求并删除/改动csrfmiddlewaretoken复核。
7. 确认样式正常加载且无需CDN；未实现的学生、借阅、历史等路径不能显示任何数据。所有新增业务入口未来仍要逐故事复验。

请回传实际操作结果与问题；人工通过后再决定状态流转，本次仅到review/in-review。

## 后续人工验收确认

用户反馈：“我已经手动验收了这些，下一步该做什么”。据此记录上述人工步骤已由用户验收通过，Story 1.1从review转为done。此前密码过弱的初始化被正确拒绝，已说明须重新设置合格密码并确认创建成功。未记录或索取用户密码。

本轮仅更新验收与状态记录，未改应用代码、未重跑测试，也未认定三机、评审机或整个系统完成。下一待开发故事为1.2“每次业务提交时声明实际管理员”，尚未开始。
