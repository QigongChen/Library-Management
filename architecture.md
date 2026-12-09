---
title: 班级图书角架构与ADR
status: final
created: 2026-12-09
updated: 2026-12-09
---

# 班级图书角架构与ADR

本稿服务于三人协作开发、老师检查仓库及10分钟演示视频，无答辩材料。采用**分层模块化单体**：同一个网页应用、一个本地数据库、统一业务命令入口。团队已确认Django＋Python＋SQLite技术基线、保守撤销方案A及纠错边界；SQLite不另部署数据库服务器。未开发代码，未验证应用启动或测试；M1/M2不视为通过。

AD-1/2的技术选择、AD-4/8的纠错边界及AD-5为用户已确认决定；其中具体事务、审计、认证、接口机制为架构设计默认规则。保留的`[ASSUMPTION]`标注说明这些机制来自快速设计推断，不代表各开发者可以自行改动；如实际验证不适用，由共享核心负责人先同步合同及验收再实施。人员实名、可用工时和机器实测是后续就绪项，不再阻止架构基线定稿。

输入：[定稿PRD](./_bmad-output/planning-artifacts/prds/prd-Library-Management-2026-12-09/prd.md)、[PRD补充](./_bmad-output/planning-artifacts/prds/prd-Library-Management-2026-12-09/addendum.md)、[产品简介](./_bmad-output/planning-artifacts/briefs/brief-Library-Management-2026-12-09/brief.md)及其补充。PRD优先于简介中尚未更新的早期待办，不修改上游定稿。

开发时以[架构主干](./_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/ARCHITECTURE-SPINE.md)的AD约束及[数据和接口合同](./_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/TEAM-CONTRACT.md)为共同依据。下列ADR承载课程要求的备选与理由；主干只保留规则，编号一一对应。批准后技术补丁版本由实际锁文件管理，语义变更保留原AD编号并更新日志。

## ADR清单

除团队已选择A并放弃本轮精确依赖方案外，表中的备选否决是架构分析，不冒充团队逐项人工否决；课程决策日志须按实际会话和判断记录，不能用ADR数量凑5条人工否决或15条决策。

| ADR | 建议选择及理由 | 备选与建议否决理由 | 影响／验证 |
| --- | --- | --- | --- |
| AD-1 `[ADOPTED：技术基线]` 结构与起步 | Django服务端模板的分层模块化单体，用官方`startproject`起步；认证、表单、迁移和测试设施配套，减少拼装 | SPA＋独立API增加两套工程、接口及构建联调；微服务增加部署与跨服务事务；Flask轻框架需要另选认证/ORM/迁移组合 | 页面层只调应用服务；无Node构建、CDN或第三方starter；基础业务自建页面，不用后台CRUD替代 |
| AD-2 `[ADOPTED：SQLite本地库；机制ASSUMPTION]` 持久化与并发 | SQLite本地文件，`IMMEDIATE`短事务串行写；课程小系统减少外部服务启动项，不部署数据库服务器 | PostgreSQL/MySQL事务能力成熟，但评审机增加数据库安装、账号与建库；仅内存锁不能跨进程；前端按钮锁挡不住双端请求；SQLite默认延迟事务不能作为本设计的抢占写锁机制 | DB唯一约束＋事务内规则；锁超时返回可重试错误，不显示成功；不得用无效的SQLite行锁假设 |
| AD-3 业务约束 `[ADOPTED: PRD]`，执行方式 `[ASSUMPTION]` | 借出、续借、归还、遗失、修复、撤销共用命令服务；在同一事务检验与更新，防跨模块漏校验 | 每页各自校验易产生两册额度和续借口径差异；仅DB CHECK无法直接覆盖学生跨行数量及逾期资格 | 同册ACTIVE唯一索引；学生最多2笔、续借0/1、逾期阻断在事务内复查；双连接竞态测试 |
| AD-4 `[ADOPTED：重登边界；机制ASSUMPTION]` 历史与恢复 | 当前关系状态＋不可变操作日志＋受影响业务字段前后快照；撤销追加反向记录，事务恢复当前状态 | 永久删除丢原始证据；单纯改状态无恢复依据；完整事件溯源及全量重放增加投影、版本迁移与调试工作 | 同一实体才可复用原ID重登，必须保留旧快照，禁止其他对象套用ID；快照不覆盖递增版本、认证数据或其他实体后续字段 |
| AD-5 `[ADOPTED：团队选择A]` 撤销依赖 | 保守资源依赖：同册或同学生所有后续有效业务操作均为依赖，提示后逆序逐条撤销；恢复后再验不变量。团队选择以此控制工期 | 精确语义依赖可少阻断，但需分析跨册额度、逾期资格、修复及再次借出，预计再增5–9人时，本轮不采用；自动级联可能一次取消多笔正确业务且需批量预览/确认；仅限最后一笔全局操作过度限制无关业务 | 团队已接受可能多撤销并重登正确记录的代价；不自动级联，不减少恢复与一致性验收。详见风险文件与链路示例 |
| AD-6 口径 `[ADOPTED: PRD]`，实现 `[ASSUMPTION]` | 服务端北京时间日期＋单一查询定义；统计与明细同快照，避免重复计数器 | 浏览器日期可被改时区绕过；定时更新逾期会滞后；缓存统计要处理撤销反向同步 | 测23:59/00:00、客户端改时区、续借当天、已还逾期历史；记录查询as_of时间 |
| AD-7 `[ASSUMPTION]` 身份与安全 | Django内置认证、数据库会话、CSRF；每个业务命令明确传实际管理员ID并快照姓名学号 | 自造token/认证增加测试面；共享会话内只存一个管理员身份会串两个操作端；独立学生账号超出PRD | HTML和直接命令入口均鉴权；退出会话失效；不开放可绕过服务的Django业务后台；身份选择仍是声明 |
| AD-8 `[ADOPTED：不撤销撤销；机制ASSUMPTION]` 重复提交与冲突 | UUID请求收据＋请求内容摘要＋目标版本检查；状态、操作、收据同事务 | 仅禁按钮挡不住重发；只检查版本无法识别响应丢失后的已成功请求；盲重试新ID会重复登记 | 同ID同内容返回原收据，同ID异内容409；新请求遇旧状态409；未知结果先查收据；首版不撤销撤销，错撤用新业务登记纠正 |
| AD-9 `[ASSUMPTION]` 协作与运行 | 三人按现有模块分工，B统一集成共享模型和写入口；单主机本地运行，锁定依赖、迁移、模拟数据 | 每人独立建表会使册号、借阅状态及统计分叉；容器强制启动增加评审机前置条件；云托管增加网络账号依赖 | A身份书目、B借还撤销、C学生查询统计和验收；冷启动与重启持久化须在12月10日前实测 |

## 技术种子与核验

技术基线版本为 Python **3.14.11**、Django **5.2.20 LTS**；SQLite使用该Python附带版本，启动自检要求≥3.31.0，测试报告记录实际版本。不另装SQLite服务。仅Python默认标准构建，不采用实验性运行模式。依赖含Django的传递依赖，后续生成精确锁文件和匹配平台的离线wheel包。

核验日期为北京时间2026-12-09。来源页面只证明当前版本和能力，不证明本项目已经跑通：

- [Python 3.14.11发布页](https://www.python.org/downloads/release/python-31411/)：发布于12月8日，提供Windows安装文件；当前工具宿主默认Python实际为3.9.7，后续不能沿用它运行拟定应用。
- [Django官方下载](https://www.djangoproject.com/download/)：5.2.20为5.2 LTS当前补丁，扩展支持至2028年4月；[兼容表](https://docs.djangoproject.com/en/5.2/faq/install/)列明5.2.8起支持Python3.14。
- [官方入门工程](https://docs.djangoproject.com/en/5.2/intro/tutorial01/)：推荐官方脚手架，不引入含额外服务的社区整套starter。
- [数据库文档](https://docs.djangoproject.com/en/5.2/ref/databases/)：SQLite最低版本、IMMEDIATE事务选项及不支持select_for_update；[SQLite事务](https://www.sqlite.org/lang_transaction.html)说明写竞争；[部分唯一索引](https://www.sqlite.org/partialindex.html)支持对ACTIVE借阅的唯一约束。

## 审议与后续

Q1技术选择、Q2撤销依赖和Q4纠错边界已关闭；Q3人员和工时留给排期。三台开发电脑及评审机的实测、统一依赖与启动交付见[兼容性与运行验收](./_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/COMPATIBILITY.md)，工期和课程门禁见[交付风险](./_bmad-output/planning-artifacts/architecture/architecture-Library-Management-2026-12-09/DELIVERY-RISKS.md)。这些是实施就绪条件，不是尚未决定的技术方案。上游PRD A-4确认状态仍待同步，最终交接不得把已确认的A方案重新交给开发者选择。

下一步先用 **bmad-spec** 把稳定AD编号和合同纳入规格伴随材料，再用 **bmad-create-epics-and-stories** 拆至少3史诗、12个实际故事，**bmad-project-context** 固化栈版本及至少8条实现规则，**bmad-sprint-planning** 做就绪检查。课程门禁确认后才进入 **bmad-build**。架构材料不是已完成的project-context、故事、README或测试证据。
