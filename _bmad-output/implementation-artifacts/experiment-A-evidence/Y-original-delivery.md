# 学生登记与查询

状态：已完成（done）。用户在本聊天人工核验后明确确认“核验无误”。

## 范围与约定

- 登记班级、学号、姓名。字段必填，去除首尾空白；长度上限依次为 100、32、100 个字符，拒绝内部控制字符。
- 学号全程使用文本，`007` 与 `7` 不相同。同班学号唯一，跨班可用相同学号；姓名不唯一。
- 班级、学号精确查询；姓名按字面子串查询，`%`、`_` 不作为通配符。多个条件按 AND 组合；空条件查询全部，每页 20 条，按班级、学号、内部编号稳定排序。
- 当前公共基础没有借阅实体或数据源，所有学生的活动借阅数量为 `0`、逾期标志为“未逾期”。未实现有借阅数据时的计算，不持久化模拟计数。
- 只新增登记与查询，没有资料编辑、借还、撤销、统计或后台入口。

## 公共服务复用

`StudentsConfig.ready()` 注册 `REGISTER_STUDENT` 命令策略与 `students` 查询策略。

登记页面复用 `OperatorSelectionForm`、管理员字段片段、`build_operator_context()` 和 `execute()`；客户端提供的账号、管理员姓名或时间不作为身份来源。每次新表单或失败重显都将管理员选择置空。失败时保留请求号和业务输入；重试原请求时应重新选择原请求中的实际管理员。成功返回 303 到收据页面，继续登记产生新请求号。

命令策略只在公共服务持有 default 的 IMMEDIATE 事务写锁期间检查重复与写入学生。学生资料、Operation、OperationResource、RequestReceipt 共用同一事务。新登记只接受空版本集合，初始版本为 1。业务快照仅含班级、学号、姓名，保留的原始输入与规范化业务快照分别存放。联合唯一约束提供数据库层保护。任何写入失败由公共边界回滚；无新增事务或提交实现。

查询经 `query()` 在 read 的只读快照内完成筛选、计数和分页，返回物化 JSON 值。收据复用账号隔离的 `request_receipt` 查询。页面要求登录、禁止缓存，登记要求 CSRF；浏览器展示固定北京时间。

路由：

| 路由 | 方法 | 用途 |
| --- | --- | --- |
| `/students` | GET | 查询 |
| `/students/register` | GET、POST | 登记 |
| `/students/receipts/<request_id>` | GET | 当前账号的成功收据 |

## 环境与运行

已检查：Windows PowerShell，标准 64 位 Python 3.14.11，SQLite 3.50.4，项目固定 Django 5.2.20。默认 PATH 的 Python 3.9.7 不用于本项目。当前目录没有 Git 元数据，无法提供提交或 Git 差异记录。

本次可见自动加载指令来自会话系统、开发者配置及用户工作区/任务信息。未发现工作区及其父目录、用户 `.codex` 内的 `AGENTS.md` 或 `AGENTS.override.md`，仓库内也未发现这两类文件。`library_core/README.md` 为主动读取的公共服务文档。

虚拟环境已配置。首次在其他机器运行时，按实际解释器路径创建环境并安装 requirements：

```powershell
& 'C:\Users\ycqg\AppData\Local\Programs\Python\Python314\python.exe' -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

人工验收前，在仓库根目录运行：

```powershell
.venv\Scripts\python.exe manage.py migrate --database default
.venv\Scripts\python.exe manage.py init_account
```

已有账号时初始化命令不会覆盖密码。密码在交互终端隐藏输入。实际管理员尚未初始化时，在 `.local/operators.json` 填写实际人员的 UTF-8 JSON 数组，然后显式导入；已有资料不会被覆盖。例如文件结构为：

```json
[{"name":"实际管理员姓名","student_no":"001"}]
```

```powershell
.venv\Scripts\python.exe manage.py init_operators --config .local/operators.json
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

打开 <http://127.0.0.1:8000/>。正常运行不要设置 `LIBRARY_DATABASE_PATH`；只对 default 执行迁移。测试数据均在临时库，不自动创建验收账号或管理员。

## 测试与复核命令

```powershell
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py test --verbosity 1
```

测试使用独立临时文件库，不向实际运行库登记测试学生。覆盖文本学号、联合唯一、同名和跨班允许、查询组合、字面通配符、分页、身份与 CSRF、303、收据账号隔离、失败保留请求号、每次选择管理员、双窗口不同管理员、并发重复/重放，以及三个公共写入阶段的故障回滚。文件测试覆盖新库、基础库副本升级且源库不变；真实 HTTP 进程停止/重启后验证资料、收据、原请求重放及退出会话。

公共基础实施前 65 项测试通过。最终结果见下方交付记录。

## 代码自审

- 已检查调用边界：业务查询显式使用 read，登记仅在公共 execute 的事务内写 default，没有直接从视图写入学生。
- 已检查身份与输入：登录账号取自服务器，管理员取本次 POST 且公共服务在锁内复查；重复字段拒绝；业务文本不转整数；模板自动转义。
- 已检查一致性：登记成功快照、资源 ID、版本与收据对应同一学生；故障注入后四类数据均为零；重放只返回原结果。
- 已修正无效请求号重显时生成收据链接可能失败的问题，仅对标准 UUID 生成链接。
- 已消除 URL 前导斜杠警告，调整公共基础阶段的“学生路由不存在”断言。
- 代码评审方式为本轮代码自审与自动化测试，未经过独立人工代码评审；用户已完成使用验收并确认“核验无误”。

## 人工验收步骤

建议使用验收专用班级名，避免与真实资料混淆。登记为持久操作，本功能没有删除或撤销入口。

1. 未登录直接打开 `/students`、`/students/register`，确认跳转登录；登录后首页出现登记与查询入口。
2. 打开登记页，确认实际管理员没有默认选中。登记“验收一班 / 007 / 张小明”，显式选择实际管理员；成功跳转收据，记录请求号、操作记录编号、学生编号。
3. 查询该班，确认学号显示 `007`，活动借阅数量 `0`，逾期标志“未逾期”。分别用班级和学号精确查询，用姓名“小明”子串查询，组合条件应同时满足；查“不存在”时显示空结果。
4. 同班同学号更换姓名再次登记，确认被拒绝且没有第二位学生。登记“验收一班 / 008 / 张小明”和“验收二班 / 007 / 张小明”应成功；同班 `7` 应作为不同学号允许登记。
5. 点击继续登记，确认管理员再次为空；漏选管理员、空白字段或超长输入不能登记。出错重显后请求号保持不变，管理员为空，需重新选择。
6. 可在两个标签页打开登记表单，分别选择不同管理员、登记不同学号；用下述只读核验查看各自操作记录中的管理员快照。
7. 打开收据后刷新，确认没有新增学生。需要验证原表单重放时，用浏览器返回原表单并以完全相同内容和管理员再次提交，应返回相同请求号与操作记录编号。不要在重试时改变管理员。
8. 停止服务后用同一命令重启；确认学生查询及已保存的收据地址仍有效。退出登录后，访问资料或收据应重新要求登录。
9. 故障回滚由自动化故障注入测试验证：`manage.py test students.tests.test_students.StudentServiceTests.test_faults_at_each_shared_write_stage_rollback_student_and_all_records`。不要在实际运行库人为破坏审计表来验收回滚。
10. 人工填写验收结论；未通过项记录复现条件。通过前始终保持“待人工验收”。

如需核对收据对应的数据库记录，运行 `.venv\Scripts\python.exe manage.py shell`，替换编号后执行以下只读查询；不输出密码或密钥：

```python
from students.models import Student
from library_core.models import Operation, OperationResource, RequestReceipt
operation_id = 1  # 替换为收据上的操作记录编号
Operation.objects.using('read').filter(pk=operation_id).values('id', 'kind', 'operator_name', 'operator_student_no', 'input', 'before_fields', 'after_fields')
OperationResource.objects.using('read').filter(operation_id=operation_id).values('resource_type', 'resource_id')
RequestReceipt.objects.using('read').filter(operation_id=operation_id).values('request_id', 'result_json')
Student.objects.using('read').filter(class_name='验收一班', student_no='007').values()
```

## 交付记录

2026-12-11 最终自动化验证：

- `pip check`：通过，无依赖冲突。
- `manage.py check`：通过，无检查问题。
- `makemigrations --check --dry-run`：通过，无遗漏迁移。
- `manage.py test --verbosity 1`：81 项全部通过，耗时 44.676 秒（公共基础原有 65 项，新增学生测试 16 项，并扩展原有真实 HTTP 重启测试）。
- 故障注入覆盖学生资料写入后、操作记录/资源关联/收据写入失败时整体回滚；两个独立连接覆盖同班同号并发与相同请求重放。
- 新库迁移、基础库副本升级且源库不变、真实进程重启后资料/收据保持及原请求重放均通过。

首次全量回归发现一个测试将合法格式但不匹配的版本集合期望为 400；按现有协议应为 409，已由独立版本冲突断言覆盖并修正该重复测试用例，最终全量回归通过。

代码自审未发现未处理的阻断问题；借阅字段仍限于已确认的无借阅数据场景。

人工验收：用户在本聊天明确确认“核验无误”，验收通过。当前状态：已完成（done）。
