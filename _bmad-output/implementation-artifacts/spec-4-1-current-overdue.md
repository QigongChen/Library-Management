---
title: 'Story 4.1 查询当前逾期名单并人工提醒'
type: 'feature'
created: '2026-12-12'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
baseline_commit: '67984bad4db5f9a1c618693411b0af8419a783fb'
story_key: '4-1-查询当前逾期名单并人工提醒'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/epic-4-context.md']
---

<frozen-after-approval reason="用户要求继续开发4.1，采用已确认故事和查询合同">

## Intent

提供受保护的当前逾期名单供管理员核对后人工提醒。仅列有效学生和实体册的 ACTIVE 且 due_on 早于服务端北京 today 的借阅，一笔一行，按 due_on、loan_id 升序；显示班级、学号、姓名、书名、册号、到期日和逾期天数。

复用统一 query('overdue', filters, account) 的单时钟/read 快照及原字段合同，默认20、最大100条；支持班级/学号/册号精确筛选及姓名/书名片段，AND组合，保留前导零，空白不筛选，非法或重复参数拒绝。北京时间到期当天不逾期、次日1天，浏览器时区无影响；归还、遗失、VOIDED及失效资料不出现，恢复ACTIVE的夹具重新参与，续借未到期不出现。

页面仅GET、鉴权及防缓存，显示查询时刻和翻页/空集状态。只提供名单，不发消息、不建立提醒任务、不写业务、审计、收据或版本。不依赖同学正在开发的E3命令；恢复夹具不冒充真实撤销联调，合并3.3后再复验。范围限4.1，无模型迁移或演示库变更。

</frozen-after-approval>

## Implementation Notes

- 无未决用户意图，无不可逆操作；这是已有合同下的小范围只读查询和页面，采用oneshot流程。
- 新增独立 `reports` 包、查询和模板。共享改动限配置注册、路由、首页链接和交付文档，减少与E3的loans/核心改动冲突。
- 复用 `catalog.validation` 的分页/书目字段及 `students.policies` 的学生字段校验；保持 `library_core.query` 边界。
- 原 `epic-4-context.md` 含4.2独立验收样例，已原样保存至 `epic-4-acceptance-examples.md` 并修正引用，再编译史诗摘要，未丢弃后续故事样例。
- 验证覆盖六条AC、输入与会话边界、名单入口、读快照一致性及无业务写入；保存专项和全量实际输出。本机Python3.14.8、Django5.2.20、SQLite3.53.1，目标Python3.14.11尚未复验。
- 实现已完成，`reports`专项10项通过（1.616秒），随后全量214项通过（156.675秒）；配置、迁移漂移、依赖及diff检查通过。证据见[验证记录](story-4-1-verification.md)及[实际输出摘要](story-4-1-final-verification.txt)。暂无人工浏览器或真实UNDO联调结果。
- 审查修正后专项13项通过（1.950秒）：新增空页返回首页、真实合法续借、命令失败后名单保留；增强实际表格字段/前导零/排序和NUL输入断言。最终全量复验另行记录。
- 最终全量217项全部通过（150.241秒，退出码0），未跳过测试；配置与迁移检查再次通过。审查者复核确认代码无阻断，最后待补的全量结果已保留，第6项关闭。Build规格done仅代表实现、自动验证和审查交付；故事冲刺review，人工浏览器与真实3.3撤销联调尚待执行。

## Review Triage Log

| 发现 | 判定与证据 |
| --- | --- |
| 1 书目筛选含NUL时可能错误匹配 | medium / patch：本机SQLite实测`LIKE '%NUL%'`可匹配任意标题；reports局部拒绝NUL，保留其他共享字段校验规则，新增title/copy_code用例。 |
| 2 超末页误报无匹配 | medium / patch：total>0而items为空可由page超范围触发；显示本页无记录并提供保留筛选的第一页链接，真实HTTP回归通过。 |
| 3 表格字段缺渲染断言 | low / patch：此前只检查元信息及query投影；新增三行完整HTML、前导零学号/册号、排序和逾期天数断言。 |
| 4 缺少真实续借链验证 | low / patch：现有规则禁止已逾期续借，不能以该非法写入制造移出名单；改为真实到期日续借，次日查询不列入，借期延至12-22。 |
| 5 命令故障后缺名单验证 | low / patch：收据插入后分别注入RETURN/MARK_LOST故障，完整状态回滚，名单及total与原查询完全一致。 |
| 6 完整回归结果仍待填 | low / patch：214项实际结果已在审查结束前补入；另清理证据中的历史pending提示，明确214为审查修正前，最终结果单列。 |
| 7 保留样例中的历史待开发措辞 | low / patch：原规划正文与数值保留，在样例文档前明确标注原始规划基线并链接当前进度和验证记录。 |

本轮按oneshot配置启用Blind Hunter，未单独运行Edge Case Hunter/Verification Gap。七项发现均逐项核对并处理，无延期项；真实E3撤销联调按原定并行边界等待合并，不冒充本次已完成的测试。
