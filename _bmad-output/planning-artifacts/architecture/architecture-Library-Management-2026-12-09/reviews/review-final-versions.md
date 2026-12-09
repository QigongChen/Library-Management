# 最终技术版本与运行交付门禁复核

日期：2026-12-09，北京时间。结论：**通过本项文档门禁，无新增critical/high/medium/low发现**。本结论只针对架构技术依据、课程输入和运行交付边界，不代表应用、机器或课程审批通过。

## 核验范围

复查根architecture.md、ARCHITECTURE-SPINE.md、TEAM-CONTRACT.md、DELIVERY-RISKS.md和新增COMPATIBILITY.md；对照本日已读的brief.md及brief/PRD两份addendum。复查期间requirements.txt和README.md均不存在，文档也均明确为实施时交付，没有伪造已生成或已按其启动。

## 技术与既有官网证据一致性

技术仍为Python3.14.11标准构建、Django5.2.20、Python附带SQLite；官方startproject、服务端模板及本地静态文件，无新命名技术或新增外部服务，故不重复浏览同日未变页面。

- [Python发布页](https://www.python.org/downloads/release/python-31411/)支持版本、12月8日发布日期及Windows安装文件声明。
- [Django官方下载](https://www.djangoproject.com/download/)及[兼容表](https://docs.djangoproject.com/en/5.2/faq/install/)支持5.2.20 LTS与Python3.14组合；未声称5.2是最新特性系列。
- [Django数据库说明](https://docs.djangoproject.com/en/5.2/ref/databases/)支持IMMEDIATE配置、SQLite最低版本以及select_for_update无效的约束；[SQLite事务](https://www.sqlite.org/lang_transaction.html)和[部分唯一索引](https://www.sqlite.org/partialindex.html)与事务及同册约束设计一致。
- TextField标准JSON及结构化依赖列保留，未重新引入JSON1隐含依赖；StaticFilesStorage固定与ManifestStaticFilesStorage禁用保留，和[本地静态资源模式](https://docs.djangoproject.com/en/5.2/ref/contrib/staticfiles/)一致。前次V-1/V-2继续关闭。
- read/default是同一数据库文件的连接别名，不是第二个数据库服务；语义上仍为单机单SQLite库。只读查询不得承接写事务资格校验的规则清晰。

SQLite确切补丁仍待目标Python环境实测，文档明确该未完成事实；未把旧宿主SQLite3.36.0当成目标运行时。实际包解析、wheel、平台条件依赖和约束能力必须在后续验收记录，不由官网兼容表推导成项目已跑通。

## 三机、宿主及评审机边界

COMPATIBILITY明确区分工具宿主、三台开发电脑和老师评审机。宿主只读结果不属于任何指定成员的验收证据；三机表全部为未执行，评审机未知，没有将一机结果复制成三机通过。

requirements.txt指定为后续统一精确依赖入口，由B集成、A按真实命令写README、C核对三机同提交及依赖文件。隔离venv、pip check、平台环境标记、离线包及不同系统分别验收均有约定，不依赖成员私有环境或复制venv。

README明确后续生成，包含版本自检、空库迁移、显式初始化、本地启动、停止重启、故障处理、测试证据、分工、AI工具/模型版本及课程产物映射。三机通过标准要求全新目录、空DB、真实闭环与持久化，并保存命令/结果；并未伪造已经执行的启动脚本。

## 课程输入对账

至少5条ADR及备选否决理由已落实为9条，且不把架构分析凑作5条团队真实否决。至少3史诗/12故事、上下文8条规则、真实冲刺状态、源码与逐条NFR证据、decision-log15/5、retrospective、实验A、README、完整交互归档与10分钟视频均保留为后续义务。实验B不适用，不自行重算评分。

模拟资料、尚无真实使用班级、M1/M2状态未知及课程方核实事项没有被包装成已满足；不额外生成答辩材料符合最新用途。课程文件名映射保留，未维护不必要副本。实验A的五项原始度量与完整方法继承PRD addendum，架构未降低对照隔离或证据要求。

## 后续实证条件

三机/评审前提、实际SQLite补丁、requirements精确内容、安装启动与NFR验证仍须后续完成；这些是明确的实施及交付条件，而非本项文档门禁缺陷。本次只改本报告，无代码、依赖安装或环境修改。
