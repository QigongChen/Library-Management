# 班级图书角

当前可登录、声明操作管理员、登记和查询实体册及学生、办理借出、续借一次、归还、破损修复和遗失登记。支持历史查询、撤销预览、逐笔撤销、同对象重新登记、当前逾期名单和首页四项统计。各业务提交共用审计、收据和只读查询。验收进度见 [迭代状态](_bmad-output/implementation-artifacts/sprint-status.yaml)。


## 课程交付与当前状态

- [README Word 说明](README.docx)介绍本人和 BMAD 智能体交互的过程、人工取舍及最终项目文件结构。
- [课程总复盘](retrospective.md)汇总度量、实验 A 的已有结果与局限，以及后续行动。
- [决策日志](decision-log.md)包含 18 条决策和 15 项逐项人工复核，附[原始会话与验证材料](_bmad-output/implementation-artifacts/decision-evidence/)。
- E1～E4 共 15 张故事均已完成。代码基线 07a021d 的目标环境全量 337 项测试通过，227.773 秒，详见[实测输出](_bmad-output/implementation-artifacts/decision-evidence/target-full-tests.txt)。
- 用户转述老师已免除实验 B，并新增 Word 说明要求，来源见[课程通知](_bmad-output/implementation-artifacts/decision-evidence/course-requirement-update.md)。
- [演示视频](docs/demo/演示视频.mp4)已归档：实际时长 **8 分 38.4 秒**，1920×1080、20 fps，约 47 MiB。若 GitHub 页面不直接播放，可下载后观看；文件信息及 SHA256 见 [视频清单](docs/demo/manifest.json)。实验 A 原始缺失数据继续按复盘披露。
- [全新目录冷启动实测](_bmad-output/implementation-artifacts/cold-start-evidence-2026-12-12/README.md)已归档 17 张原始截图：提交 fb43b7d，Python 3.14.11、Django 5.2.20、SQLite 3.50.4，新环境安装、迁移、初始化、登记→借出→归还→历史及重启前后首页数据保留均有证据支持。归还后及重启后首页均为总册 1、可借 1、在借 0、逾期 0。未将单次验证记为三机通过，其他机器及完整兼容性合同仍有未覆盖项。
- [实验 A 统一补充复核](_bmad-output/implementation-artifacts/experiment-A-evidence/supplementary-review-2026-12-12.md)已完成，16 项统一检查 X 通过 16 项、Y 通过 9 项。原Y可见文本对话现已[找回并归档](_bmad-output/implementation-artifacts/experiment-A-evidence/Y-original-visible-conversation.md)：截至验收6次用户输入，交付后咨询1次单列；7条原始模型上下文均为gpt-6.1-sol/high。补测不替代历史首轮独立评审。

## 成员分工与贡献记录

以下姓名和队友分工由王嘉铭（2601020012）在当前会话提供，并与 Git 提交主题及已有交付记录对照。规划与代码实现分开列示，重叠故事注明各自承担的部分。[声明来源](_bmad-output/implementation-artifacts/decision-evidence/team-declaration-source.json)

| 姓名及学号 | Git 作者标识 | 实际承担内容 | AI 工具与模型 |
| --- | --- | --- | --- |
| 蓝志民（2601027160） | lzm | 完善 E1、E2 的故事规划，覆盖 FR-1～10，共 9 张故事。代码工作包括 Story 2.4 管理员停号后的原号恢复、2.5 遗失登记与结束借阅、4.1 当前逾期名单、4.2 首页四项统计与库存核对。 | Codex，GPT 6.1，由本次用户声明提供。 |
| 陈啟功（2601020049） | qigongchen | 完成架构文档、故事划分，实施 E1（Story 1.1～1.4）、Story 2.1～2.3 及 E3（Story 3.1～3.4），负责实验 A，并参与合并和验收记录。 | Codex，GPT 6.1，由本次用户声明提供。 |
| 王嘉铭（2601020012） | jw2569451-rgb | 完善 E3、E4 六张故事（3.1～3.4、4.1～4.2）及规划门禁。实施 Story 2.4 归还与破损修复并完成测试、评审处置和收尾。逐项作出 15 项人工复核选择及理由，推动审计数据库保护、统一文本校验与历史重放兼容修正。整理决策日志、原始消息附件、README Word、总复盘和实验 A 统一补充复核材料，并提交交付成果。 | Codex，本会话元数据记录 gpt-6.1-sol、gpt-6.2-sol，原始标识及来源已归档。 |

王嘉铭（2601020012）负责 E3/E4 的规划与门禁，陈啟功（2601020049）负责 E3 代码实现，蓝志民（2601027160）负责 E4 代码实现。Story 2.4 由王嘉铭（2601020012）完成归还与破损修复主体，蓝志民（2601027160）完善管理员停号后的原号恢复。实验 A 原实验由陈啟功（2601020049）负责，王嘉铭（2601020012）整理并补做验收交付后的统一复核。

代码基线 07a021d 共 43 次提交，qigongchen 32 次、lzm 7 次、jw2569451-rgb 4 次，包含合并提交。此后文档提交另计。提交数用于定位过程证据，不等同于人工工作量或贡献占比。

## AI 使用声明

三名成员均使用 Codex，结合 BMAD Method 6.12.4 的技能和工作流组织规划、实现、测试、评审及交付。智能体辅助读取材料、生成草稿和实现、执行检查、整理证据，成员负责范围确认、方案取舍、人工复核和交付核对。

蓝志民（2601027160）和陈啟功（2601020049）的模型按本次用户提供的名称记为 GPT 6.1，其他队友会话尚无逐轮模型元数据。王嘉铭（2601020012）当前聊天的可核验标识为 gpt-6.1-sol、gpt-6.2-sol，详见[模型元数据来源](_bmad-output/implementation-artifacts/decision-evidence/course-notice-and-model-provenance.json)。另已找回实验 Y 的原始会话，7 条逐轮上下文均为 `gpt-6.1-sol / high`，时间和来源见 [Y 来源归档](_bmad-output/implementation-artifacts/experiment-A-evidence/Y-original-visible-conversation.json)。这些标识不代表精确后端构建版本，也不证明其他会话配置。关键人工判断及消息见[决策日志](decision-log.md)和[证据目录](_bmad-output/implementation-artifacts/decision-evidence/)。

## Windows 冷启动

2026-12-12 已有一次按下述流程在 `D:\Library-ColdStart` 的独立目录实测，过程、截图和未覆盖项见 [冷启动记录](_bmad-output/implementation-artifacts/cold-start-evidence-2026-12-12/README.md)。CMD 跨盘进入目录需使用 `cd /d D:\Library-ColdStart`；以下命令在 PowerShell 中执行。本地登录账号和密码由 `init_account` 交互创建，每份新目录使用自己的账号。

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
.venv\Scripts\python.exe manage.py test --verbosity 2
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

以上是1.2的身份接缝背景。公共核心已提供 `library_core.commands.execute`、`library_core.queries.query` 与三张审计表，中立运行说明见 [公共核心说明](library_core/README.md)。公共提交冻结后，catalog注册REGISTER_COPY及copies查询，students注册REGISTER_STUDENT及students查询，页面只调用上述服务。

实际验证与验收边界见 [Story 1.1 验证记录](_bmad-output/implementation-artifacts/story-1-1-verification.md)。人工验收前故事不标 done。

Story 1.2 的逐AC结果和人工验收步骤见 [Story 1.2 验证记录](_bmad-output/implementation-artifacts/story-1-2-verification.md)。

## 常见启动问题

- 端口占用：先停止已运行服务，或改为 `127.0.0.1:8001` 并使用对应地址。
- 提示缺表：使用同一 `.venv` 解释器运行上述 migrate；不要手工改库。
- 解释器或安装失败：核对 ` .venv\Scripts\python.exe --version` 为3.14.11；当前全局 Anaconda 3.9不能替代它。旧 pip 若遇代理错误，可使用上面的 uv 安装命令。
- 终端不能隐藏密码：初始化会明确拒绝，请在普通交互式 PowerShell 重试；不要把密码写进脚本或命令参数。
- 锁竞争或路径权限错误：停止重复服务、检查目录可写后重试。首次生成密钥时串行启动；不要同时在新目录启动多个进程。
- 停服备份：确认服务已停止后复制 `.local` 到安全目录。恢复前先保留当前副本，再恢复原库及原密钥；不要只换密钥或直接SQL修补。

Story 1.1 的19项回归保留；最终101项测试通过（63.939秒），其中accounts43项、公共核心22项、catalog36项。三路内置评审和修正复核完成；2026-12-11用户确认Story 1.3人工验收通过，状态为done。公共准备证据见 [公共核心验证记录](_bmad-output/implementation-artifacts/library-core-verification.md)，实体册逐AC及人工步骤见 [Story 1.3 验证记录](_bmad-output/implementation-artifacts/story-1-3-verification.md)。其他两台开发机、评审机和离线安装尚未实测。

## 实体册登记与查询（Story 1.3）

更新代码后先停服务、备份 `.local`，使用同一解释器执行 `.venv\Scripts\python.exe manage.py migrate --database default`，然后按原命令启动。迁移已在临时空文件库及真实1.2库的副本验证；自动验证没有升级演示库。

登录后从首页进入“登记与查询实体册”（`/copies`）。填写册号、书名、作者，并为本次提交显式选择管理员。三字段去首尾空白，长度分别64/200/100，册号保留前导零且历史唯一；同名书可使用不同册号。登记成功303跳到受保护收据。书名/册号筛选分别为子串/精确，组合条件取AND；列表默认每页20，最多100，按新登记在前。页面时刻为北京时间。

失败页面保留原输入与请求号，不显示业务列表。刷新失败的POST或重试沿用原请求号；“查询本次是否已成功”只查当前账号收据，404仍需原号重试。只有开始独立的新登记时点击相应链接；不要为了重试另开新登记。缺失或格式错误的请求号需保留原始表单查明，页面不会悄悄替换请求号。

给B/C的接缝：catalog.commands.RegisterCopy在default锁内检查全历史册号；catalog.queries.project_copy统一投影册况与可借原因。Story 2.1已在同一read快照内批量接入真实ACTIVE借阅，current_loan_id及可借状态由其派生。业务页面不得直接写ORM、另造审计/收据或查询session事务。


## 学生登记与查询（Story 1.4）

Story 1.4 已接入主项目，2026-12-11用户确认本项目人工验收通过，状态done；E1四张故事全部完成。Y 原始交付保存在 [原始证据](_bmad-output/implementation-artifacts/experiment-A-evidence/Y-original-delivery.md)，集成修正及本轮实测单独见 [Story 1.4 验证记录](_bmad-output/implementation-artifacts/story-1-4-verification.md)。Y 原报告的81项不代表本轮测试，也不能与X的101项相加。

先停止服务并备份 `.local`，执行 `.venv\Scripts\python.exe manage.py migrate --database default`，再按原命令启动。自动验证只使用临时空库和含原图书/身份/审计/收据的基线副本，未升级演示库。保留Y原 `students/0001_initial`，新增0002修正字段与有效标志，不导入Y数据库。

登录后从首页进入“登记与查询学生”（`/students`）。班级、学号、姓名去首尾空白后上限64/32/100，保留前导零。班级与学号联合全历史唯一，同名异号或跨班同号可登记。每次显式声明管理员，成功303跳转已有统一收据。班级和学号精确匹配，姓名按字面子串匹配，条件取AND；仅列有效学生，按id降序，默认20条、最多100条，超末页为空。页面显示北京时间。

失败时保留输入和原请求号，沿用同号重试；已成功同号同内容返回原收据，改变内容或身份返回冲突。不要以新请求号替代不确定的重试。

Story 2.1已接入 `students.policies.loan_projection_source(student_ids, today)`：在已有read快照内批量提供含student_id/status/due_on日期的借阅事实。统一投影仅计算ACTIVE笔数，due_on早于北京时间today才逾期。现由真实Loan表批量读取ACTIVE记录，不存独立额度计数。

最新集成验证：独立评审修正后，父流程137项测试全部通过（106.676秒），依赖、配置和迁移检查通过。失败页支持保留原内容的同号重试及收据查询；学生与图书入口均保留。用户随后确认Story1.4主项目人工验收通过，Story1.4与E1均为done；此处为Story1.4验收时的历史记录；Story2.1最新验证另见下方。

## 借出（Story 2.1）

从首页“办理借出”（`/loans`）依次选择实体册、学生并确认；可按册号/书名或班级/学号/姓名筛选。确认页展示册况、当前在借/逾期和预计14天借期，每次显式选择实际管理员。最终借出日取取得写锁后的服务端北京时间，到期日加14天，实际日期和借阅编号保存在成功收据中。

学生最多在借两册，有当前逾期不能新借；只有有效GOOD且无ACTIVE借阅的册可借。确认后资料版本变化会拒绝，请明确重新选择并确认。失败页保留原版本、ID、操作者和请求号，提供原号收据查询及原样重试；不确定是否成功时沿用原号，不能用新号代替重试。

自动验证仅迁移临时空库或含E1资料/审计/收据的副本，未升级演示库。人工试用前先停止服务并备份`.local`，再使用同一解释器执行`manage.py migrate --database default`并启动服务。逐AC证据、测试命令、隔离人工验收及重启步骤见 [Story 2.1验证记录](_bmad-output/implementation-artifacts/story-2-1-verification.md)。2026-12-12用户确认Story 2.1主项目人工验收通过，该段保留 Story 2.1 验收时记录；当前 E2 五张故事均为 done，详见迭代状态。

Story 2.1最终验证：独立评审修正后，父流程165项测试全部通过（143.508秒），依赖、Django和迁移检查均通过。漏选管理员可保留原请求补选，暂时失败仍原号原内容重试；UI显示中文册况及北京时间。用户随后确认人工验收通过，故事已为done。本次只同步验收记录，未重跑测试或提交推送。

## 归还与破损修复（Story 2.4）

1. 登录后打开[借阅记录](http://127.0.0.1:8000/loans/records)，找到在借记录，进入归还确认页。选择完好或破损，再选择本次实际管理员。破损归还需要填写备注。
2. 保存后核对收据。完好册可再次借出。破损册暂停外借，两种归还均释放原借阅名额。借阅记录保留归还时间、状况和破损备注。
3. 到实体册查询页找到破损册，进入修复确认页。选择实际管理员后登记修复。册况恢复为完好，原归还备注仍可在借阅记录中查询。

遇到资料版本已更新的提示，回到列表重新确认。若无法确认请求是否成功，先按原请求号查询收据，原样重试时继续使用同一个请求号。

测试和人工验收步骤见 [Story 2.4 验证记录](_bmad-output/implementation-artifacts/story-2-4-verification.md)。

## 登记遗失（Story 2.5）

登录后从首页进入“查询借阅、续借、归还与遗失”，找到在借记录并打开“查看并确认遗失”（`/loans/:id/lost`）。核对册号、学生、借出和到期日，显式选择本次实际管理员，再确认登记遗失并结束借阅。成功跳转原号收据；借阅记录显示遗失时间（北京时间），与归还记录分别展示。

遗失释放此笔额度并退出当前逾期，保留原学生、借期及续借次数；遗失册仍计有效总册，但不可借或修复。失败时保留原号、版本和输入，身份失效可补选管理员；结果不确定时先查询原号收据并原样重试。版本变化须回到列表重新确认。

本故事不新增迁移，不操作演示库。自动验证及人工确认、收据、列表和退出保护的验收记录见 [Story 2.5 验证记录](_bmad-output/implementation-artifacts/story-2-5-verification.md)。

## 当前逾期名单（Story 4.1）

更新代码后重启本地服务，登录并从首页进入“查询当前逾期名单并人工提醒”（`/overdue`）。每笔逾期借阅单独显示，按到期日、借阅编号升序排列，包含班级、学号、姓名、书名、册号、到期日及天数；请核对后逐一人工提醒。此入口只查询名单。

班级、学号和册号精确匹配，姓名和书名按片段筛选，多条件同时满足。空白条件不筛选，学号及册号保留前导零。默认每页20笔，翻页保留筛选；刷新获取最新状态，页面显示本次查询的北京时间。到期当天不逾期，次日为1天，浏览器时区不参与计算。

归还、遗失、撤销借出或失效资料退出当前名单，恢复为在借后按当前到期日重新判断。4.1独立使用现有资料与借阅状态；真实撤销命令在Epic 3合并后复验，当前恢复用例为状态夹具。无需新增迁移，未新增首页四项统计。[验证与联调记录](_bmad-output/implementation-artifacts/story-4-1-verification.md)记录本轮实际检查及边界。


## 人工复核后的审计与文本规则

2026-12-12 用户选择加强数据库层保护并统一业务文本控制字符规则，原始判断和验证见 [决策日志](decision-log.md)与[实施验证](_bmad-output/implementation-artifacts/decision-evidence/implementation-verification.md)。

迁移 `library_core.0003` 为操作日志、资源关联、请求收据和撤销记录安装 SQLite 触发器，拒绝 UPDATE、DELETE 及替换既有主键或唯一键的 INSERT OR REPLACE。正常追加、同号收据重放和逐笔撤销继续走业务服务。迁移升级及反向迁移保留已有审计数据。

持有数据库文件及 DDL 权限的人仍可删除触发器或替换文件，文件访问权限由操作系统管理。常规 `flush` 受到审计保护。`manage.py test` 的专用测试运行器在测试清理事务内撤下触发器并恢复，确保后续测试仍启用保护。

书目、学生、管理员候选、破损备注和撤销原因统一先去除首尾空白，再拒绝 Unicode `Cc` 控制字符，最后执行原字段的必填及长度规则。内部换行、制表符、C0/C1 和 DEL 均拒绝。Unicode 格式字符 `Cf` 继续按原文本规则处理。历史资料及审计快照保留原值，查询与撤销恢复沿用原记录。账号和密码使用 Django 认证规则。
