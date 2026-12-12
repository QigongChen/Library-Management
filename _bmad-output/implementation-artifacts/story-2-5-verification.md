# Story 2.5 遗失登记验证记录

2026-12-12。实现遵循已批准的 `spec-2-5-mark-lost.md`，冻结区未改动。故事冲刺状态为 review，人工验收尚未执行，不据自动测试将故事标 done；Build规格按流程收尾标为done，仅表示实现及审查已交付。没有新增迁移，也未升级或写入演示库。

## 环境与执行

- Windows；使用仓库 `.venv/Scripts/python.exe`。
- 实际 Python 3.14.8、Django 5.2.20、SQLite 3.53.1。规划 Python 为 3.14.11，本机该版本尚未验证，其他开发机和评审机未验证。
- 测试 `default` 指向系统临时目录下独立 SQLite 文件，`read` 镜像同文件；竞争通过线程各自的独立连接真实提交。重启测试另建 `lost-restart-*` 临时目录，迁移空库、结束首个命令子进程，再由新进程重放原号。
- 首次沙箱内聚焦运行：6项通过，重启测试因系统临时目录权限失败（WinError 5）。获准在沙箱外运行同一测试后通过；没有为规避错误改动业务规则。

| 命令 | 实际结果 |
| --- | --- |
| `.venv\Scripts\python.exe manage.py check` | 通过，0项问题 |
| `.venv\Scripts\python.exe manage.py makemigrations --check --dry-run` | 通过，No changes detected |
| `uv --cache-dir .local/uv-cache pip check --python .venv/Scripts/python.exe` | 通过，4个包兼容（默认uv缓存被沙箱拒绝访问后改用仓库内缓存） |
| 首轮 `.venv\Scripts\python.exe manage.py test loans.tests.test_lost --noinput --verbosity 2` | 修正前7项通过，4.562秒；本地日志 `.local/story-2-5-focused-output.txt` |
| 首轮 `.venv\Scripts\python.exe manage.py test --noinput --verbosity 2` | 修正前199项通过，146.795秒，退出码0；摘要和当轮双连接响应已保存至[可随变更复核的证据](story-2-5-final-verification.txt) |
| 评审修正后 `.venv\Scripts\python.exe manage.py test loans.tests.test_lost --noinput --verbosity 2` | 12项专项通过，4.794秒，退出码0；逐用例结果及三组双连接响应见[专项证据](story-2-5-final-verification.txt) |
| `PYTHONOPTIMIZE=1`下 `.venv\Scripts\python.exe manage.py test loans.tests.test_lost.LostProcessRestartTests --noinput --verbosity 2` | 1项通过，3.026秒；子进程持久状态检查显式抛错，不受优化删除assert影响；见[重启证据](story-2-5-final-verification.txt) |
| `git diff --check` | 通过；既有epic上下文文件有换行提示 |

本轮实现修正只运行上述12项专项和优化模式下1项重启测试，未重跑全量；评审修正后的最终全量结果由父流程追加。首轮199项不能视为修正后的全量结果。

父流程随后对最终文件完整运行 `manage.py test --noinput --verbosity 2`：**204项全部通过，158.941秒，退出码0**。配置检查、迁移漂移检查及4个依赖包的一致性检查再次通过。[保留证据](story-2-5-final-verification.txt)追加了这次全套摘要、12项遗失测试结果和三组真实竞态响应；本机完整输出为 `.local/story-2-5-final-full-output.txt`。199项是首轮历史，204项为最终结果，二者不可相加。

## 验收矩阵与证据

测试均为模拟学生与管理员，不含真实学生数据。自动用例在 `loans/tests/test_lost.py`：

| 场景 | 已执行断言 |
| --- | --- |
| 正常遗失、额度、当前逾期（AC1～3） | 北京2026-12-12 00:01:02结束到期日12-11的借阅；两笔ACTIVE降为一笔，无当前逾期。原学生、借出/到期日和续借一次保留。Loan/Copy LOST、三版本1→2；有效册总数仍2，不可借、无ACTIVE。实际BORROW遗失册返回COPY_UNAVAILABLE；释放额度后BORROW另一完好册成功并恢复两笔ACTIVE。 |
| 北京午夜及其他逾期 | 到期当天23:59:59尚未逾期，次日00:00:00逾期1天；两侧实际POST遗失，UTC结束时刻与北京遗失时间吻合，只有次日提示曾逾期。遗失一笔后另一逾期仍占一笔额度，真实BORROW和RENEW均OVERDUE_BLOCKED且全状态不变。 |
| 精确审计 | 输入仅loan_id；前后字段恰为Loan.status/ended_at和Copy.condition；关联恰为COPY/STUDENT；账号、操作者ID/姓名/前导零学号和UTC时刻精确一致。 |
| 身份、格式与优先级（AC4/7） | 匿名、无管理员、非法ID/字段、三版本缺失/过旧、失效学生/册、不存在借阅、已结束及已LOST册均拒绝；旧版本优先于领域规则。每次比较Loan/Copy/Student/Operation/OperationResource/RequestReceipt全部持久字段，无部分变化。 |
| 真实页面提交与恢复 | 活动列表投影can_mark_lost为true，解析实际列表中该笔借阅的遗失链接并跟随；确认按钮为可提交且无disabled，随后真实提交。真实CSRF令牌渲染/提交、缺失/错误CSRF、漏选管理员补选、预检查后管理员失效可补选另一人、额外/重复字段、篡改路径ID、额外GET参数；保留原号/ID/版本。BUSY恢复保留全部原内容；成功303跳原收据。真实execute提交后在响应跳转阶段抛错产生HTTP500，原号收据仍可查询，原POST重放303且全状态不变、仍只有一条操作/收据。 |
| 展示及退出保护 | 确认与列表显示北京时间；收据成功文案，遗失列表显示遗失时间和曾逾期，与归还分开，结束后按钮禁用；注销后确认/列表/收据及POST均受保护。 |
| 真实双连接竞争（AC5） | 同一临时文件、两个独立SQLite连接用Barrier同步MARK_LOST和RETURN、MARK_LOST和RENEW、两个不同请求的MARK_LOST；每组恰一个成功，另一STALE_VERSION；核对获胜操作种类、原借出日、到期日/续借次数、结束状态/时刻、三版本仅各加一次及唯一操作/收据和两条资源关联。三组日志包含请求号、输入、时钟、两响应和最终状态/版本，见[保留证据](story-2-5-final-verification.txt)。 |
| 故障整体回滚 | 收据实际插入后抛故障；比较全部业务/审计/收据字段完全一致，随后同号成功。 |
| 原号重试、冲突与重启（AC6/8） | 同号同内容返回原收据无状态变化；改loan_id或操作者冲突；新进程原号重放仍仅一条操作/收据，三版本2。遗失册提交REPAIR拒绝并保持LOST。 |

完整历史页面和首页统计页面属后续Epic，没有在本故事新增；现有有效册及ACTIVE派生口径继续使用。

## 待执行人工验收

以下步骤尚未人工执行，不能记为通过。使用专门验收库和模拟数据；启动前按README备份已有`.local`，避免用演示库做自动验收。

1. 登录，准备模拟学生在借图书。打开借阅记录，进入遗失确认；核对书目、前导零册号/学号、借出/到期日、北京时间及请求号。漏选管理员提交，核对原号、ID和版本保留，可补选。
2. 选择管理员并确认遗失；核对303后的原号收据、借阅结束、学生额度释放。对曾逾期记录核对当前逾期消失；刷新原POST或原号重试只得到原收据。
3. 在借阅记录筛选遗失，核对借阅人、日期、遗失时间及曾逾期提示，与归还区分。实体册仍在有效册列表，显示遗失且不可借，无修复入口。
4. 双窗口分别确认同一笔归还和遗失，提交后仅一种结束成功，另一提示版本变化，刷新再核对。此步骤为人工体验核对，自动双连接竞争证据另见上表。
5. 退出登录后重新访问确认、列表、原收据并重放POST，应回到登录页；登录后沿原号查询收据，避免换号重办。

## 限制

人工浏览器验收、Python3.14.11及其他机器尚未验证。本次没有找回、赔偿、删除、撤销或历史/统计新页面。实现阶段未提交或推送；父流程在验证完成后保存本地Git提交，未推送远程。
