# 技术版本与课程输入核验

审查日期：2026-12-09，北京时间。判定：**草案可供团队审议；无critical/high，1项medium、1项low建议在定稿前补齐**。未运行应用或安装拟定依赖，不能证明评审机可启动。

## 独立官网核验

| 草案声明 | 核验结果 | 官方依据 |
| --- | --- | --- |
| Python3.14.11已发布且有Windows安装器 | 一致；12月8日发布，页面列Windows x64安装器及其他平台文件 | [Python发布页](https://www.python.org/downloads/release/python-31411/) |
| Django5.2.20为5.2 LTS当前补丁，支持至2028年4月 | 一致；不是最新特性系列，但仍在LTS支持期 | [Django下载](https://www.djangoproject.com/download/) |
| Django5.2.20支持Python3.14 | 一致；5.2.8开始加入3.14支持 | [Django兼容表](https://docs.djangoproject.com/en/5.2/faq/install/) |
| SQLite支持IMMEDIATE事务，Django可配置 | 一致；Django5.1起有transaction_mode选项；短事务及禁ATOMIC_REQUESTS适合该设计 | [Django数据库文档](https://docs.djangoproject.com/en/5.2/ref/databases/)、[SQLite事务](https://www.sqlite.org/lang_transaction.html) |
| SQLite的select_for_update无锁效果 | 一致；不能借此宣称行锁保护 | [Django数据库文档](https://docs.djangoproject.com/en/5.2/ref/databases/) |
| 部分唯一索引可限制ACTIVE借阅同册唯一 | 一致；此项仍须后续迁移生成与竞态测试验证 | [SQLite部分索引](https://www.sqlite.org/partialindex.html) |
| 官方startproject作为起步工程 | 一致；无需依赖未知社区starter | [官方教程](https://docs.djangoproject.com/en/5.2/intro/tutorial01/) |

## 发现

### V-1／medium：SQLite最低版本不足以表达JSON字段的运行前提

位置：根architecture.md“技术种子与核验”、主干Stack及TEAM-CONTRACT实体表。

快照、原始输入、result_json已成为共享合同，但持久化方式未固定。若B选择Django JSONField，SQLite版本≥3.31.0本身不保证JSON1可用；无扩展环境可在迁移／system check时失败。官方说明JSONField依赖JSON1，3.38起默认启用。[Django数据库文档](https://docs.djangoproject.com/en/5.2/ref/databases/)

建议：明确采用JSONField并在启动自检中验证JSON函数／Django系统检查通过（可提高运行下限并仍检查能力），或明确TextField＋统一JSON编码，不让两位开发者分别决定存储方式。当前Python官方二进制很可能已满足，但尚未安装检查，不能把可能当保证。

### V-2／low：本地静态资源启动方案缺少storage约束

位置：主干AD-9及DELIVERY-RISKS运行约定。

`DEBUG=False + runserver --insecure`适合作为受限本地演示选择，文档已限制非生产。但官方说明此模式要求staticfiles启用且不支持ManifestStaticFilesStorage；若A采用哈希manifest存储，仍符合现有静态资源在仓库的规则，却可能导致评审启动后样式不显示。[Django staticfiles](https://docs.djangoproject.com/en/5.2/ref/contrib/staticfiles/)

建议：固定本地评审为默认StaticFilesStorage、启用django.contrib.staticfiles，非敏感静态文件与受保护数据严格分离；后续冷启动验证样式实际加载。无需为此新增生产服务器依赖。

## 课程输入对账

已核对产品简介、其addendum及PRD addendum：三人、电脑端网页、管理员单账号、人工提醒、每册独立编号、四项统计、并发要求均保留；未扩张学生账号、自动通知等范围外功能。

DELIVERY-RISKS已覆盖至少3史诗/12故事、上下文8条规则、真实冲刺状态、NFR证据、真实决策日志15/5、实验A、retrospective、README与录屏，以及工作流文件名到课程文件名映射。没有把这些尚未生成的东西虚报为完成。实验B明确不适用，评分及模拟真实使用者门槛留给课程方，不自行重算或声称满足。

新用户明确“不需要答辩”已落实为只交仓库和视频；没有再生成答辩包。保留课程M1/M2状态未知也合理：不把用户不需答辩材料推断为课程审批已通过。

下游README仍须逐项采用输入补充的完整要求，特别AI工具和模型版本、原始会话归档及决策日志字段；当前文档只设计这些交付，不应当作已补齐README。

## 证据边界

版本网页已独立打开核验；未检验wheel下载、离线安装、SQLite实际补丁、JSON1、本地启动或性能。草案已明确未知评审机、当前Python3.9.7不合拟定基线、离线包尚待验证，无运行成功的虚报。Q1/Q2/Q4仍阻断定稿，Q3阻断可信排期，符合快速草案先审议的要求。

## 修正关闭核验（2026-12-09）

仅复核V-1/V-2对应修改，没有重新审查全篇，也没有执行应用测试。

- **V-1已关闭（设计层）**：TEAM-CONTRACT已明确原始输入、快照与result_json存TextField标准JSON，由B统一序列化及校验、拒绝NaN；禁止JSONField和SQL JSON路径查询，依赖/资源/唯一键使用结构化列。主干AD-4同步该约定，消除了隐含JSON1前置条件。
- **V-2已关闭（设计层）**：主干AD-9固定`django.contrib.staticfiles.storage.StaticFilesStorage`并禁止`ManifestStaticFilesStorage`，仍限定本地课程演示用途。后续启动验收仍须验证staticfiles配置与实际样式加载，不把文档修正等同于运行通过。

本轮发现已全部关闭；技术审查无遗留critical/high/medium/low项。既有Q1至Q4审议及实际环境验证继续按文档执行。
