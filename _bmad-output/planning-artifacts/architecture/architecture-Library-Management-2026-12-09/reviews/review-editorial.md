# 架构人读材料编辑检查

按bmad-architecture的doc_standards调用bmad-review，仅对architecture.md、DELIVERY-RISKS.md和COMPATIBILITY.md做structure→prose检查，不编辑主干中的AD及接口规则。

三份文档用于帮助三人小组遵守架构合同、安排交付，并让老师核查仓库。结构镜头采用决策记录／风险计划与验收指南模型；word_metrics.py统计合计7418词（该工具的中英文混合计数）：architecture.md 2449、DELIVERY-RISKS.md 3327、COMPATIBILITY.md 1642。未指定长度目标。

| Pass | 原位置 | 建议 | 处理 |
| --- | --- | --- | --- |
| structure | DELIVERY-RISKS的高风险判断位于两表之后 | MOVE至目标日期段后、工作量表前 | 已采纳；净字数变化0，不改估算 |
| structure | COMPATIBILITY宿主观测与三机未验收表 | PRESERVE，区分观察与真实验收 | 已保留证据边界 |

| prose | architecture.md技术版本仍称“建议” | 改为“技术基线版本” | 已采纳，与用户确认状态一致 |
| prose | “当前工作机”及“可访问当前电脑”指代不清 | 改为“当前工具宿主”及“Codex能够访问待验收电脑” | 已采纳，不混淆宿主与三机 |

没有为了字数删减已确认需求或课程证据要求。文字镜头两项修正均已采纳，不改业务语义。
