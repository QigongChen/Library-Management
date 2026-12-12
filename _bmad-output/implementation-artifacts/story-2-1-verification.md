# Story 2.1 借出验证与人工交接

2026-12-12。实现依据冻结规格 `spec-2-1-borrow-available-copy.md` 及其context；自动验证、内置评审和用户主项目人工验收均已完成，Story 2.1为done，E2完成1/5。实施阶段未自动提交或推送Git，自动验证未迁移演示库。后续故事仍backlog。

## 实现范围

新增Loan完整基础字段、PROTECT关系、ACTIVE部分唯一和状态/续借/版本/结束字段约束。BORROW沿用execute的最外层IMMEDIATE事务、锁后单次服务器时钟、身份快照、幂等和审计收据。有效实体→版本集合/值→册况/ACTIVE→逾期/额度按顺序检查；失败不新增状态或审计。COPY/STUDENT各+1，Loan从1开始，before为空，after仅新Loan业务字段。

先补TEAM-CONTRACT的borrow_form查询合同，再实现一次read快照确认。三步GET选择册/学生/确认，POST提交原版本、UUID、身份，303跳统一收据。失败页不加载业务列表，原字段原号重试；真实ACTIVE同时驱动图书可借/当前借阅编号及学生册数/逾期。

## 自动命令与结果

原始完整日志：[story-2-1-test-output.txt](story-2-1-test-output.txt)。所有命令使用本仓库`.venv/Scripts/python.exe`：

- `-m pip check`：exit 0。
- `manage.py check`：exit 0，无问题。
- `manage.py makemigrations --check --dry-run`：exit 0，无漂移。
- `manage.py test --verbosity 2`：exit 0，159项全部通过（139.120秒），含原137项及新增22项。
- 最后将HTML ID字段设为不自动去空白，并补充空白/全角/重复ID拒绝后，定向复跑`loans.tests.test_borrow.BorrowViewTests.test_identity_csrf_unknown_dates_stale_and_exact_failure_form_retry`：1项通过（0.228秒）。

生成Loan初始迁移时，Django调用black可执行文件遇到Windows权限错误；迁移文件成功生成，后续漂移检查通过。旧迁移均未改写。

## 七项AC证据

| AC | 实际验证 |
| --- | --- |
| 2.1.1 | `test_ac_fixed_december_ninth_fourteen_days`固定北京2026-12-09→12-23；`test_normal_snapshot_dates_versions_receipt_and_replay`断言状态、版本、字段快照、身份、原子收据；另有北京跨日测试。 |
| 2.1.2 | `test_same_copy_race`文件SQLite独立连接同步起跑，恰一成功；`test_same_copy_waiter_enters_domain_with_predicted_current_versions`门控第一写锁、第二等待，以预测正确新版本证明COPY_UNAVAILABLE。 |
| 2.1.3 | `test_conditions_active_limit_overdue_and_due_today`以新鲜版本验证册况/已借/额度/逾期及当日未逾期；拒绝前后借阅/版本/审计/收据一致。 |
| 2.1.4 | `test_last_slot_race`与`test_last_slot_waiter_enters_domain_with_predicted_current_versions`证明最多一成功、ACTIVE≤2，门控败者真实LIMIT_REACHED。 |
| 2.1.5 | 服务测试、实际表单测试与独立进程重放：同号同内容原收据；版本或操作者改变为幂等冲突，不新增操作。 |
| 2.1.6 | Loan、COPY、STUDENT、Operation、Resource、Receipt各写入后故障均全回滚；实际文件库BEGIN锁及COMMIT BUSY均原号重试成功。 |
| 2.1.7 | 直接匿名/缺操作者、实际HTTP缺操作者/CSRF/伪造日期/未知和重复字段、退出保护；日期取服务器北京日期。 |

并发双响应、输入、时钟、原预期版本、门控锁顺序与最终ACTIVE/版本在完整日志`BORROW_RACE`行。两种旧版本竞态只允许STALE_VERSION/BUSY；另以当前版本再次验证真实领域拒绝。同册ACTIVE部分唯一由直接DB约束测试独立验证。

## 持久化与兼容

`test_populated_e1_copy_upgrade_and_borrow_across_processes`只在临时目录构造E1库，保存图书、学生、账号、操作者及原审计/资源/收据行，SQLite backup到副本再迁移Loan。逐表行完全保持，源SHA256保持；副本成功借出后，新解释器用原号原内容重放得到原收据。日志`BORROW_UPGRADE_RESTART`保留本轮指纹。

`BorrowHttpRestartTests`通过真实CSRF HTTP登录、三步确认表单提交借出、停服再启，验证原会话、真实图书/学生页面、收据及原表单重放。`test_confirmation_keeps_copy_student_and_versions_in_one_snapshot`在两次资源读取之间启动独立写连接，确认该响应仍同时读取原版本，下一响应可看到更新。

E1原回归保留；仅更新两个已过时的“/loans不存在”断言，分别验证登录保护和实际选择页面，/admin及未来接口仍404。

## 评审修正后最终验证

2026-12-12，三路内置评审和父流程核对完成；11条发现已逐条记录于规格Review Triage Log，8项直接补丁已完成，2项低级未来护栏建议未扩展，1项跟踪记录同步，无延期项。补齐字段错误、原号/原版本身份补选、无DB失败回退、独立新借出提示、北京时间及中文册况原因；新增精确审计快照值、双学生同册及结束借阅不占额/不逾期验证。

定向修正测试曾有一项新测试把UUID对象与字符串直接比较，修正断言后相关测试通过。父流程随后独立重新执行依赖、Django、迁移漂移和完整测试，全部exit0：**165项全部通过，用时143.508秒**，含既有137项及新增28项，无跳过。原始输出见 [最终独立验证](story-2-1-final-verification.txt)；前文159项为评审前历史结果。没有改写library_core及E1既有迁移，没有迁移演示库，没有提交或推送。

交付时状态为review；用户后续确认主项目人工验收通过，现为done，E2保持in-progress，2.2～2.5仍为backlog。

## 人工验收步骤与结论

2026-12-12用户明确确认“Story 2.1 主项目人工验收通过”，验收通过。以下保留交付时提供的操作步骤，验收依据为用户本次确认。本轮只更新记录，没有额外执行这些操作或重跑自动测试，165项证据保持原样。

建议先停服务并备份`.local`。可在单独PowerShell会话将`LIBRARY_DATABASE_PATH`设为新的临时文件绝对路径，在该库执行migrate、init_account、init_operators及runserver；结束后删除该环境变量。不要直接升级演示库用于测试。

1. 登录后登记三册有效GOOD模拟图书及一名模拟学生；从首页依次选册、筛学生、确认。核对操作者、预计日期、成功收据借阅编号及实际+14日期；图书显示不可借，学生在借1。
2. 保留原确认POST并原样重提，应回同一收据；重新选已借册应拒绝。第二册可借给同学生，第三册新请求应LIMIT_REACHED，册数仍2。
3. 两窗口分别选择同册或为同一学生争第二名额，仅一成功。若收到STALE_VERSION，明确重新选择/确认后应按真实资格拒绝。
4. 退出后回看确认页/收据和提交旧表单均转登录，身份不继承。CSRF缺失应403。
5. 停服务再用同库同密钥启动，查看两页真实状态和原收据；原UUID原内容重放仍返回原收据。
6. 破损/遗失/逾期等无本故事业务入口，使用上述自动夹具结果验收，不通过演示库直接SQL修改伪造人工通过证据。

续借、归还、修复、遗失、撤销、专门资格解释界面均未实现；其他机器和离线环境尚未验证。用户本次主项目人工验收确认仅将Story 2.1标为done，不代表后续故事完成。
