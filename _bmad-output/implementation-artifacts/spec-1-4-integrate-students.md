---
title: 'Story 1.4 集成学生登记与查询'
type: 'feature'
created: '2026-12-11'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '0fc2d131151c67eb4044a79aafcd8248318c9ff9'
story_key: '1-4-登记并查询学生'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/story-1-4-contract-notes.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

将Y组学生功能接入主项目，满足AC-1.4.1～7，和图书功能共存；保留原始实验，再单列集成修正。

## Boundaries & Constraints

沿用execute/query及主线P1，不覆盖公共核心、图书功能或原Y目录。只登记查询；不开发E2/E3、不导入Y运行库。保留原0001，增量迁移；只在隔离库或副本验证。用户主线人工验收前不得done。

## I/O & Edge-Case Matrix

| 场景 | 输入 | 预期 |
| --- | --- | --- |
| 登记 | 有效身份及三字段 | trim、保留前导零；有效学生、version1及审计/收据同事务；303至统一收据 |
| 拒绝 | 空白、超64/32/100、重复同班同号 | 字段错误400或重复409，无部分写入；同名异号/跨班允许 |
| 查询 | 班级/学号精确、姓名子串、分页 | 仅有效学生；id降序，20/最大100；student_id、has_overdue、today等合同字段 |
| 借阅夹具 | ACTIVE/已结束、到期当日/次日 | 活动笔数和逾期正确；无Loan生产为0/false，不冒充已实现借还 |
| 权限/故障 | 匿名、缺身份/CSRF、锁或写入失败 | 按合同拒绝/回滚；失败保原输入和请求号，安全同号重试 |
| 并发/重放 | 同业务键或UUID | 唯一成功；同号同内容返回旧收据、异内容冲突 |

</frozen-after-approval>

## Code Map

- Y的`students/`、`templates/students/`可复用，差异逐项见context合同调查。
- `catalog/views.py`及`queries.py`已有错误边界、统一收据和分页范例；保留原实现。
- `config/`、首页及CSS只合并入口；公共核心P1保持原样。

## Tasks & Acceptance

- [x] `experiment-A-evidence/`、`experiment-A-Y-source-manifest.json`：原样归档及校验；来源路径均在同目录合同调查。
- [x] `students/{models,policies,forms,views,urls,apps}.py`及`migrations/`：导入Y并修正合同、有效标志、快照、投影和错误边界。
- [x] `templates/students/`、`config/{settings,urls}.py`、`templates/accounts/home.html`、`static/app.css`：接入GET/POST学生页和统一收据，保留图书导航。
- [x] `students/tests/`、`accounts/tests/{test_auth,test_restart}.py`：七项AC、实际分页/投影、故障并发、重启及含图书资料副本升级；保留原回归。
- [x] `README.md`、`story-1-4-verification.md`、`experiment-A-run-record.md`、`sprint-status.yaml`：保存输出、人工步骤及真实X/Y比较；缺失数据明确标注，原始Y与集成修正分开。

验收：Given原始Y快照，When核验归档，Then逐文件SHA256一致且原目录未改。Given含图书资料的基线副本，When升级和联调，Then原记录保持且学生七项AC通过。Given待用户验收，When自动验证完成，Then仅置review，不置done。

## Implementation Notes

用户已明确“批准并继续”；按磁盘上的本版本规格实施，主项目人工验收前保持review。不得提交或推送Git变更。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 核实与处置 |
| --- | --- | --- |
| blind-1 GET渲染数据库错误 | medium | query成功后管理员候选在render中读库，位于GET捕获范围外；可在实际候选迭代故障时触发。将现有数据库失败边界延伸到该render，并补故障测试，patch。 |
| blind-2 重试丢弃未知字段 | medium | BUSY可发生在未知字段校验之前，allowlist随后丢弃额外字段，使原无效提交重试后变有效。原样保留非CSRF多值字段，patch。 |
| blind-3 重试页缺收据查询 | medium | 不确定是否成功时仅有重试，没有按有效原UUID查收据入口；无数据库校验UUID并加入既有收据链接，patch。 |
| blind-4 同号重试可编辑内容 | medium | 暂时失败页允许修改业务字段却复用UUID，已提交时会造成幂等冲突。重试提交固定原内容，改动使用独立新登记，patch。 |
| blind-5 学生收据显示空册号 | low | student_ids有值而copy_ids为空时仍显示实体册标题及动作；按实际受影响资源显示，patch。 |
| blind-6 共享收据错误只回图书 | low | 404/500使用catalog/error，只有copies恢复入口；新增明确学生入口并断言URL，patch。 |
| blind-7 学生错误页标签错 | low | href为students而显示查询实体册；直接改为查询学生，patch。 |
| blind-8 查询失败丢筛选 | low | 错误页未保留原GET URL，暂时失败后难以原条件恢复；显示原查询重试链接，patch。 |
| blind-9 回归依赖外部Y目录 | medium | test_migrations条件读取开发机绝对目录，另一机跳过，原目录后续变化可能干扰回归。测试只验证归档；原目录一致性作为本轮独立来源检查，patch。 |
| blind-10 缺已填充0001升级验证 | medium | 当前测试覆盖图书基线/空库，未验证0001学生行经0002保留。补临时库含学生行的升级与新有效默认值验证，覆盖历史100字符值不被截断；不导入运行库，patch。 |
| edge-1 GET候选迭代失败 | medium | 与blind-1相同位置/根因，分别核实后并组，以同一渲染边界修正和测试解决。 |
| gap-1 未提交实际重试表单 | medium | 现测试只断言失败响应，没有解析并提交其表单；删除隐藏operator_id仍不被发现。补CSRF真实表单重试、身份/原UUID及四表唯一断言，patch。 |
| parent-1 迁移归档行尾断言 | medium | 原0001为CRLF，当前core.autocrlf=true；正常LF检出会让原始字节断言失败。归档仍按原字节SHA核验，工作树迁移按规范化行尾文本核对，patch。 |

全部13项逐条判定后，GET两项按同根因并组；其余均为已有路径直接修正或补测试，无需改变冻结意图、无延期项。修复后由父流程运行完整验证，记录真实结果。

处置完成：全部补丁已核对，父流程独立全量137项通过（106.676秒）。新增真实失败表单重提、GET选项迭代故障、收据导航和已填充0001升级验证；外部来源核验单列，归档回归兼容Git行尾差异。无延期项。

## Verification

用`.venv/Scripts/python.exe`执行`-m pip check`、`manage.py check`、`manage.py makemigrations --check --dry-run`及`manage.py test --verbosity 2`。空库和升级测试使用临时文件，不改演示库；记录实际结果，不将Y报告81项当本轮结果。

首轮实现验证132项通过（104.263秒）。三路评审修正后，父流程重新独立执行依赖、配置及迁移漂移检查，全部通过；完整137项通过（106.676秒），无跳过。证据和人工步骤见 [验证记录](story-1-4-verification.md)。原Y64文件校验不变，公共核心/依赖未改，实施阶段未迁移演示库、未提交推送。之后的人工验收结论见下节。

## 人工验收结论

2026-12-11（北京时间），用户在本聊天明确确认“Story 1.4 主项目人工验收通过”。据此将本规格和冲刺Story 1.4更新为done；E1四张故事现均为done，epic-1同步完成，回顾仍为optional。本轮仅更新记录，没有修改应用代码、重新运行测试或操作数据库。既有137项自动验证证据及Y原始归档保持不变；E2未开始，实验A缺失度量与局限仍按原记录保留。
