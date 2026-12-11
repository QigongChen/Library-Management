# Story 1.3 实体册登记与查询验证

2026-12-11。公共基线：`f4906e3fd254cb6996d46130a8d8fa1c236ee093`。X在公共冻结与中立快照导出后实施；首次实现未改library_core，评审后作公共修正P1（见末节），没有实施Y。三路内置评审、修正及父流程全量复核已完成；用户在本聊天明确确认“Story 1.3 人工验收通过”，当前done。实验控制及局限另见experiment-A-run-record.md。

## 实际执行

环境：Python3.14.11、Django5.2.20、SQLite3.50.4。

| 命令或检查 | 结果 |
| --- | --- |
| `.venv\Scripts\python.exe -m pip check` | No broken requirements found |
| `.venv\Scripts\python.exe manage.py check` | 0 issues |
| `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run` | No changes detected |
| `.venv\Scripts\python.exe manage.py test accounts library_core catalog --verbosity 2` | 父流程最终101项通过，63.939s；accounts43+library_core22+catalog36 |
| 临时空文件库迁移、新进程HTTP登记→停服→重启→查询/收据/原号重发 | 通过，真实服务进程与cookie；仅模拟数据 |
| 真实1.2库只读backup至临时副本后全迁移 | 通过，账号/候选/session逐行不变，业务表为空；源文件SHA256不变，未打印密码或session内容 |
| 首次实现时 `git diff f4906e3fd254cb6996d46130a8d8fa1c236ee093 -- library_core` | 当时为空；评审批准的后续公共干预见末节 |

完整测试输出及实际UUID、两响应、输入、时钟、四表计数保存在 [story-1-3-test-output.txt](story-1-3-test-output.txt)。生成迁移时本机black启动WinError5，迁移成功，后续漂移检查通过；无新依赖。

## 逐AC自动验证

| AC | Given / When / Then 实测 | 证据 |
| --- | --- | --- |
| 1.3.1 | 有效身份与带空白三字段→登记→trim、保留007、GOOD/true/version1，操作者UTC快照、操作、COPY关联及收据一致，HTML303 | test_services.test_register_audits_exact_business_fields_and_utc_identity；test_views.test_rendered_form_csrf_identity_hidden_fields_and_navigation |
| 1.3.2 | 同册号（含失效）→新UUID登记→409 INVALID_INPUT字段错误；同书名异册号007/7独立 | test_duplicate_including_ineffective_rejected_same_title_other_code_independent |
| 1.3.3 | 空白/超64、200、100/非字符串/未知字段→提交→400且四表无副作用；刚好最大长度通过 | test_all_empty_overlength_and_nonstring_fields_rejected_without_writes；test_exact_lengths_trimmed_and_leading_zeroes_preserved；HTML字段错误/刷新测试 |
| 1.3.4 | GOOD/DAMAGED/LOST及失效夹具→精确册号/书名子串/AND/分页→合同封套及投影，排除失效，id降序，20/100限制 | test_copies_projection_filters_and_ineffective_exclusion；test_pagination_defaults_cap_and_invalid_unknown_filters；真实并发插入期间总数/明细同快照测试 |
| 1.3.5 | 临时文件库两独立连接同步不同UUID抢007→恰一成功一409重复，册/操作/资源/收据各1且version1 | CatalogConcurrencyTests.test_different_uuids_same_copy_exactly_one_success；原始两响应见测试输出 |
| 1.3.6 | 匿名/过期/伪会话/注销/缺身份/CSRF/异内容同UUID→拒绝无新增；跨账号收据404 | test_services的身份及幂等测试；test_views的权限、两窗口、收据隔离、冲突/503保号测试 |
| 1.3.7 | 状态后操作前、操作后资源前、收据前注入故障→四表均0；原UUID重试成功且version1 | test_state_operation_resource_receipt_faults_rollback_and_original_id_retries；无关完整性失败不冒充重复测试 |

另验证：同UUID同内容双连接重放原收据；独立持锁者造成约5秒BUSY/503/retryable=true，原号可重试；页面错误不额外query或显示业务列表；返回物化对象事务外零查询。固定UTC时刻2026-12-10T16:01:00Z，HTML确为2026-12-11 00:01:00北京时间。date过滤器会按全局UTC二次转换，已改为视图固定+08格式化字符串并增加断言。锁内身份失效时HTML重定向登录。

## 人工验收步骤（用户已确认通过）

2026-12-11（北京时间）用户在本聊天确认验收通过，规格及冲刺状态据此更新为done。以下保留交付时的验收步骤；未另行收到逐步骤截图、录像或设备信息，不补造验收细节。本次只更新文档，没有重跑自动测试。

1. 停服备份.local，执行 `.venv\Scripts\python.exe manage.py migrate --database default`，再运行 `.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload`。
2. 登录，从首页进入实体册页面，显式选择管理员，登记模拟册号007/书名/作者，确认跳收据与列表可查、前导零保留、北京时间正确。
3. 开始独立新登记，再填007，确认重复409；改为7且相同书名，确认独立成功。
4. 空白书名、超长字段验证字段错误，确认原请求号不变；重试沿用原号。通过原表单重复提交应回同收据，改同号内容应冲突，不额外建册。
5. 册号精确、书名子串、两者组合筛选；无匹配时空列表。列表只展示有效实体册，当前新登记显示完好可借。
6. 两窗口选择不同管理员，各登记一册；退出后旧页面、收据及POST均应跳登录。停止重启后原数据、收据仍存在。

## B/C接缝和剩余边界

页面只调用公共execute/query；catalog在应用启动时注册REGISTER_COPY和copies。册字段验证集中catalog.validation供表单/直接服务共用；共享JSON/UUID/版本解析仍在冻结核心。多态COPY资源ID由创建策略验证，不声称具备实体外键。

未实现Loan，因此生产current_loan_id=null。纯project_copy测试覆盖ON_LOAN及原因顺序，只证明投影形状；E2须接入真实ACTIVE映射并复验。不提供重登、学生、借还、撤销、历史或统计入口/表。其他机器、离线能力、课程审批及人工验收不由本自动结果代替。并发测试是两条独立服务连接，其303/409为服务结果的HTTP映射；没有冒充已完成双浏览器并发实测或录像。另列真实HTTP重启测试，两类证据分别保留。

## 评审修正及公共基线干预

公共修改精确文件为 `library_core/commands.py`、`library_core/queries.py`、`library_core/models.py`、`library_core/tests/test_core.py`。修复服务输出/存储JSON错误误报客户端400、意外查询异常未归INTERNAL_ERROR、位置参数bulk_create upsert可绕过追加保护。保持实际输入400和领域错误；服务输出故障在事务清理后返回通用500，写事务回滚。独立公共补丁提交为 `339eddbd9e4d0b18c77d0c953f5b947f0eb63107`，保留原冻结点与原zip；另一组中立导出及干预时序见实验记录。

catalog修复：取消浏览器maxlength硬截断，后台仍按trim后64/200/100验证；十位ASCII页码与等值整数采用相同范围；POST上下文/表单/渲染DB失败均有不查询候选的重试页面，保留原请求号/字段，已证明SQLite BUSY/LOCKED才503，其余通用500。收据404/临时失败保留有效UUID及同号GET重试链接。新增分页真实链接、顺序、边界及三种册况的HTML断言。

实现代理先运行修改所覆盖模块：`manage.py test catalog.tests.test_views catalog.tests.test_services catalog.tests.test_concurrency library_core.tests.test_core --verbosity 2`，56项通过（29.501s）。父流程随后独立全量101项通过（63.939s），依赖、系统及迁移漂移检查均通过。完整输出与观测证据分别保存于 [story-1-3-review-fix-output.txt](story-1-3-review-fix-output.txt) 和 [story-1-3-test-output.txt](story-1-3-test-output.txt)。独立读快照阻塞真实COMMIT时，已观察收据插入后四表各1，约5.351秒后BUSY并完整回滚四表各0，释放读快照后原UUID重试成功。另有执行前独立EXCLUSIVE锁测试验证503、字段/请求号保留且没有业务写入。

三路评审及两项父预审共15条逐项归档在规格Review Triage Log；有效发现已修正并验证，一条分页发现为重复，一条低级收据摘要建议经核实拒绝，无延期项。首次完整评审需修正，按实验预定口径为0/1；最终测试通过不改写首次结果。此故事交付时为review，现经用户人工验收转done；1.4及其他未实施故事保持backlog。
