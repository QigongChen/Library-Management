# 草案审查修正索引

2026-12-09。三份独立报告保留检查时的发现与后续复核；本索引说明最终文档处理，不是代码测试证据或课程门禁批准。

| 来源 | 发现 | 草案处理 |
| --- | --- | --- |
| review-rubric R-1、review-seams H2 | 版本对象及查询DTO可有不兼容实现 | 固定版本键、错误形状、filters/items、特殊查询封套及完整BORROW例 |
| review-seams H1 | 全局IMMEDIATE与只读DEFERRED边界未固定 | AD-6及合同固定default/read同文件、显式using、query_only及事务内物化 |
| review-seams M1 | 失效资料重登无法获取当前版本 | 补受保护registration_preview；同步名称总表和失效资料可见范围 |
| review-versions V-1 | JSONField隐含JSON1能力 | 明确TextField标准JSON，无SQL JSON查询；依赖查询固定结构化资源列 |
| review-versions V-2 | --insecure静态存储不兼容风险 | AD-9固定StaticFilesStorage，禁ManifestStaticFilesStorage |

机械检查：lint_spine零发现；本地Markdown链接检查无缺失。独立输入对账覆盖PRD、PRD补充、产品简介与原补充；未静默删除需求。Q1—Q4仍为待审议事项，草案不标final，不声明已可启动或通过NFR测试。审议后的最终定稿仍须同步被批准决定及关闭证据。

后续确认（2026-12-09）：用户已选择方案A，Q2关闭、AD-5采纳；上述独立报告保留当时审查状态作为历史记录。当前剩余为Q1/Q4及排期Q3。本轮只把已审查的方案A从假设改为采纳，未改变依赖算法和一致性要求，未运行应用测试。

最终确认（2026-12-09）：用户进一步确认Django＋Python＋SQLite且不另部署数据库服务器，并明确Q4同一对象原ID重登、保留旧快照、不支持撤销撤销。Q1技术选择/Q2/Q4均已关闭。新增COMPATIBILITY用于跟踪三机验收与后续统一requirements.txt/README；当前宿主旧Python观测没有作为成员电脑验收结果。

最终独立门禁见review-final-rubric.md、review-final-seams.md、review-final-versions.md，均无未解决阻断项；新增same_entity_ack表单解析及registration_preview完整对象的两处接缝已修正并复核。架构可定稿，Q3人员工时、三机实际运行及M1/M2仍待后续落实。
