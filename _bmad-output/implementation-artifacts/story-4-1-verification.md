# Story 4.1 当前逾期名单验证

2026-12-12。基线 `67984bad4db5f9a1c618693411b0af8419a783fb`。独立reports模块消费既有Loan/Student/BookCopy及统一query边界；未改动loans的模型、命令、查询、视图或路由，便于与正在开发的Epic 3合并。

## 本轮检查

实际环境 Python 3.14.8、Django 5.2.20、SQLite 3.53.1。目标Python3.14.11和其他开发/评审机未复验。所有自动用例使用临时文件库及模拟资料，未迁移或写入演示库。

| 命令 | 实际结果 |
| --- | --- |
| `.venv/Scripts/python.exe manage.py test reports --noinput --verbosity 2` | 10项通过，1.616秒。 |
| `manage.py check` | 通过，0项问题。 |
| `manage.py makemigrations --check --dry-run` | 通过，No changes detected。 |
| 首轮 `manage.py test --noinput --verbosity 2` | 审查修正前214项通过，156.675秒，退出码0；保留摘要、10项专项结果及边界/快照输出见[证据](story-4-1-final-verification.txt)。 |
| 审查修正后 `manage.py test reports --noinput --verbosity 2` | 13项通过，1.950秒。最终完整回归另行追加。 |
| 最终 `manage.py test --noinput --verbosity 2` | 217项全部通过，150.241秒，退出码0，无跳过；[最终证据](story-4-1-final-verification.txt)。 |
| `uv --no-cache pip check --python .venv/Scripts/python.exe` | 4个已安装包兼容。 |

## 六条验收标准

| AC | 已执行的专项验证 |
| --- | --- |
| 4.1.1 北京自然日 | 到期日北京23:59不列入，次日00:00仅一笔、逾期1天；切换-12/+14激活时区仍相同，Clock每次只取一次。页面按北京时间显示服务端时刻，客户端时区头不参与计算。 |
| 4.1.2 逐笔排序 | 显式构造借阅编号9、4、2；返回[4,9,2]，天数[2,2,1]。同名异班学生可区分，同学生两笔不合并；班级/前导零学号组合筛选正确。 |
| 4.1.3 结束及失效排除 | 实际执行完好归还、破损归还、遗失，另有VOIDED及失效册/学生夹具；只保留仍逾期的一笔，total=1。 |
| 4.1.4 恢复与续借 | 使用三种恢复后的ACTIVE状态夹具，三笔各出现一次且均1天；续借到未来的记录排除。此项不声称已执行真实UNDO。 |
| 4.1.5 筛选/分页/只读 | 21笔按20+1翻页，无重复漏项；精确/片段/AND/空白/无匹配、字面通配符和长度/分页边界；真实首页入口、筛选表单、翻页链接、空集与错误页。查询前后Loan/Copy/Student/Operation/OperationResource/RequestReceipt全部字段相同，无新增业务写入。 |
| 4.1.6 访问控制 | 匿名、注销、过期会话和停用账号的页面均跳登录，直接query拒绝AUTH_REQUIRED；错误页不返回业务行；页面防缓存，POST不能作为业务入口。 |

额外文件库快照验证：read与default同文件，read启用query_only。独立SQLite写连接在count之后尝试提交结束状态；同次响应total及items均为旧快照，写入提交后新查询均为空，输出已物化。该用例验证真实SQLite提交边界，写入本身使用明确的状态夹具更新，不冒充撤销命令联调。

独立审查还补齐了：NUL书目筛选拒绝（避免SQLite LIKE截断）、超末页与无匹配的区分及保留筛选返回第一页、实际表格完整字段/前导零/顺序、到期日执行真实RENEW后次日不逾期，以及RETURN/MARK_LOST收据写入后故障整体回滚后仍保留原逾期行。共有13项专项，不能把10项、13项和全量结果相加。

Blind Hunter七项发现逐项处理，审查者复核确认无代码阻断，最终全量结果已追加完成。Build规格done表示开发、自动验证与审查完成；故事冲刺保持review，未将自动测试或恢复夹具记为人工/真实撤销联调通过。最终完整输出位于本机`.local/story-4-1-final-full-output.txt`，可随提交复核的摘要及13项用例结果已保留至上述证据文件。

## 与Epic 3并行的边界

新增代码集中在reports及其模板/测试。共享挂接是settings应用注册、根路由include和首页链接；另同步README、合同和冲刺记录，合并时保留双方追加内容。现有E4库存样例已原样移至[验收样例](epic-4-acceptance-examples.md)，epics引用已同步；新的epic-4-context为编译摘要。

尚待同学交付3.3后，用真实撤销归还、遗失和续借命令再查询名单复验。没有发送提醒消息、创建自动任务或实施4.2。人工浏览器验收尚未执行；不能把夹具结果或自动测试写为人工/真实撤销联调通过。

人工可用模拟数据登录，从首页进入名单，核对筛选、两页翻页和退出保护；当前实际结果见[保留证据](story-4-1-final-verification.txt)。首次专项10项包含在首次全量214项中，审查后新增验证另有13项专项。
