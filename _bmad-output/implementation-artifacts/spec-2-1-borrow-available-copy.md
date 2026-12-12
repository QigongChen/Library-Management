---
title: 'Story 2.1 借出可借实体册'
type: 'feature'
created: '2026-12-12'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '0fda9ef74c6f519a37654936dafbbf79e7760e11'
story_key: '2-1-借出可借实体册'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/story-2-1-contract-notes.md']
---

<frozen-after-approval reason="人工批准后冻结">

## Intent

管理员选择图书和学生、声明操作者，完成安全借出；书目与学生页随真实借阅更新，覆盖AC-2.1.1～7。

## Boundaries & Constraints

复用execute/query和统一收据，保留E1；不实现2.2专门解释界面、续借、归还、修复、遗失或撤销。仅验证临时库/副本，不迁移演示库。自动验证及内置评审后保持review，人工验收前不done。

## I/O & Edge-Case Matrix

| 场景 | 输入/状态 | 预期 |
| --- | --- | --- |
| 借出 | 两实体有效、册GOOD无ACTIVE、学生无逾期且少于2笔 | ACTIVE、北京时间当日+14天、续借0；两资源版本各+1、Loan版本1；审计与收据原子提交 |
| 拒绝 | 不存在/失效、满额、逾期、已借/破损/遗失 | 合同错误，无状态/版本/日志/收据增量 |
| 版本/格式 | 缺多错资源键、过期值、伪造日期/未知参数 | 按格式、收据、存在、版本、领域顺序拒绝；POST不补新版本 |
| 竞态 | 同册或争第二名额，文件库双连接 | 至多一成功；另用受控新版本证明真实资格拒绝，最终额度≤2 |
| 重放/故障 | 同号同/异内容，任一写入或提交失败 | 原收据/幂等冲突；失败全回滚，保号重试 |
| 身份/日期 | 匿名、退出、缺操作者/CSRF，北京跨日 | 拒绝无副作用；日期只取锁后服务端时刻 |
| 查询/页面 | 选择、确认、成功及重启 | 读快照一致，提交原版本；实际日期收据可见，册不可再借，学生数量/逾期真实派生 |

</frozen-after-approval>

## Code Map

- `library_core/{commands,queries,serialization}.py`：复用事务、Mutation、收据与严格协议，不另造写核心。
- `catalog/queries.py`、`students/policies.py`：现有真实Loan接缝；细则见context调查。
- `catalog/views.py`、`students/views.py`、`accounts/`：复用鉴权、身份和保号重试；无既有Loan模型或同史诗前置实现。

## Tasks & Acceptance

- [x] `_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md`：先补借出表单只读查询合同，保留其余接口。
- [x] `loans/{models,commands,queries,apps}.py`、`migrations/0001_initial.py`：Loan约束、BORROW、原子版本/快照、borrow_form一次读快照。
- [x] `loans/{forms,views,urls}.py`、`templates/loans/`、`config/{settings,urls}.py`：三步GET选择确认、POST借出、身份/版本校验及原样重试。
- [x] `catalog/queries.py`、`students/policies.py`、`templates/{accounts/home,catalog/receipt,students/students}.html`：真实ACTIVE投影、借阅编号/日期/导航和提示更新。
- [x] `loans/tests/`及受影响E1测试：矩阵、两类真实竞态与领域校验、DB约束、故障回滚、实际表单、迁移和重启；保留原回归。
- [x] `README.md`、`story-2-1-verification.md`、`sprint-status.yaml`：真实命令/结果、七项AC、人工步骤及交接，未测不填通过。

验收：Given七项故事AC，When分别验证，Then每项有实际通过证据。Given含E1资料的副本，When升级，Then原行与源指纹保持。Given自动检查及评审通过，When交付用户，Then故事仅review、后续故事仍backlog。

## Implementation Notes

2026-12-12用户明确“批准并继续”，按本规格执行；人工验收前保持review，保留既有资料和迁移。本轮不提交或推送Git变更。

## Spec Change Log

## Review Triage Log

| 来源 | 判定 | 核实与处置 |
| --- | --- | --- |
| blind-1 表单错误丢失 | medium | BorrowForm无效只返回统一文本，隐藏ID/UUID/版本的具体错误不可见；保留字段错误并以可理解标签显示，patch。 |
| blind-2 漏选身份无法原号纠正 | medium | OPERATOR_REQUIRED失败页只有隐藏字段，原样重试不会修复空身份；允许原UUID/版本下显式补选身份，暂时数据库失败仍为无DB原样重试，patch。 |
| blind-3 暂时失败新请求措辞 | medium | BUSY/INTERNAL_ERROR下“重新选择并确认新请求”容易被当作重试；明确查询原收据/保号重试与独立新借阅的区别，patch。 |
| blind-4 册况显示不完整 | low | 已有condition/reasons未展示，确认页仅不可借；直接显示既有册况和原因中文标签，不扩展2.2专门解释界面，patch。 |
| blind-5 时区显示 | medium | select/confirm直接输出UTC as_of，与北京显示约定不一致；使用现有beijing_time并标注北京时间，patch。 |
| blind-6 空白破损备注DB约束 | low | 直接ORM能插入空格备注；本轮唯一BORROW入口只写ACTIVE及null结束字段，无RETURN入口。非日常可达，修复需增加未来状态护栏；依低级复杂性规则拒绝扩展，不宣称DB校验了所有空白备注。 |
| blind-7 更多结束组合约束 | low | 可直接构造ACTIVE携带结束状况，实际BORROW始终写null；现约束已覆盖合同明确的结束时刻和RETURNED要求。建议增加的组合护栏非本轮日常路径且需处理VOIDED例外，依低级复杂性规则拒绝扩展。 |
| blind-8 同册竞争仅同学生 | low | 现有门控已能进入COPY_UNAVAILABLE分支，但不同学生竞态仍缺独立覆盖；补双学生同册独立连接及领域拒绝验证，patch。 |
| blind-9 已结束借阅过滤覆盖 | medium | 当前真实投影主要用ACTIVE，closed状态来自模型合法夹具，未核验真实ORM过滤和额度；补RETURNED/LOST/VOIDED过期夹具，验证不占额、不产生当前逾期及正确册况，patch。 |
| blind-10 规格跟踪滞后 | low | 未勾选清单和早期“尚未实施”确为旧阶段文本，不是应用错误；拒绝作为需回退设计的代码发现，按交付事实同步任务与验证记录，不改冻结意图。 |
| gap-1 借出快照仅测键名 | medium | 真实Loan与收据正确仍可能留下错误after_fields值；已核实测试缺少完整值断言，补所选ID、实际日期/状态/续借/空结束字段的精确快照断言，patch。 |

三路结果均已收齐，edge-case-hunter无新增发现。以上11项逐条核实后，8项进入直接补丁，2项低级护栏建议拒绝扩展，1项规格记录同步；无延期项，不改变冻结业务范围。

处置完成：8项补丁已核对并复测。父流程完整165项通过（143.508秒），其中既有137项、新增28项；依赖、Django、迁移漂移检查通过。补充真实CSRF身份纠正、错误恢复、中文册况/北京时间、精确快照值、双学生同册竞态和已结束借阅过滤；无延期项。人工验收未执行，spec保持in-review、冲刺review，后续故事backlog。

## Verification

用`.venv/Scripts/python.exe`执行`-m pip check`、`manage.py check`、`manage.py makemigrations --check --dry-run`和`manage.py test --verbosity 2`；已保存并发双响应/最终数据库核对及人工借出、重复/满额拒绝、退出与重启步骤。

实施阶段已完成：159项完整测试通过（139.120秒），依赖/配置/迁移检查通过；HTML ID格式收紧后定向复测通过。父流程已检查实际差异、七项AC与矩阵对应的已运行测试；进入三路内置评审，最终独立验证和人工验收尚未完成。

后续最终独立验证165项全部通过（143.508秒），无跳过；依赖/配置/迁移检查均exit0。原始输出见 [最终验证](story-2-1-final-verification.txt)，人工步骤见 [交付记录](story-2-1-verification.md)。上段为评审前阶段历史。未迁移演示库、未提交推送，用户人工验收前不标done。

## 人工验收结论

2026-12-12（北京时间），用户在本聊天明确确认“Story 2.1 主项目人工验收通过”。据此将本规格及冲刺2.1从review更新为done；E2完成1/5，保持in-progress，2.2～2.5仍为backlog。上文待验收状态为交付阶段历史。本轮仅同步记录，未修改应用代码、重跑测试、操作数据库或提交推送；沿用既有165项自动测试及内置评审证据。
