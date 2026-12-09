# 最终架构接缝复查

日期：2026-12-09。范围：根architecture.md及本目录ARCHITECTURE-SPINE、TEAM-CONTRACT、DELIVERY-RISKS、COMPATIBILITY。仅文档检查；没有运行应用、安装依赖或验证三台电脑。

判定：**通过文档接缝门禁；未发现未解决的高／中优先级问题。** 两处小合同表述经父代理修订并独立复核关闭。已审查的SQLite事务、当前状态与字段快照恢复、依赖逆序撤销、幂等和资源版本方案无需重新推翻。团队已接受方案A、技术栈及Q4，不应重问这些选择。

## 修订关闭核验

- M1关闭：same_entity_ack已明确属于payload，内部布尔true；HTML checkbox固定value="true"，统一适配仅接受字符串"true"，缺省false、其他值拒绝，重新生效为false则INVALID_INPUT。原始声明仍入不可变快照，避免任意非空字符串真值转换。
- L1关闭：registration_preview完整返回对象已包含existing_record并引用唯一形状说明；无旧键为null且can_reregister=false，明确转新建流程。

以下保留初次发现供真实修订追踪，不再列为未解决项。

## M1：同一对象确认字段需明确其传输位置与布尔解析

位置：TEAM-CONTRACT“命令及适配入口”，原第42–51行。

规则已要求重登必须`same_entity_ack=true`并保存声明，但REGISTER_*的payload表格尚未出现该可选字段，也未明确HTML表单到内部payload的布尔转换。一个页面开发者可按HTML默认checkbox提交`same_entity_ack=on`，服务开发者可按内部合同只接受JSON布尔true；两者都意图遵守“必须确认同一对象”，实际却无法重登。

最小补充：same_entity_ack固定属于REGISTER_*的payload；首次新建省略，重新生效必须是统一表单解析器产出的布尔true，缺省为false并拒绝重登。明确HTML checkbox取值和解析规则，或让表单传固定`true`值；不要用任意非空字符串转布尔（字符串`false`不能变成true）。同一确认字段应纳入原始输入快照及请求摘要。该补充执行既有Q4，不改变用户选择。

## L1：registration_preview的返回字段清单存在两份不完整描述

位置：TEAM-CONTRACT原第51行与第111行。

前文已规定同时返回existing_record，并给出COPY/STUDENT对象字段；后文完整返回对象仍为`{as_of,resource_type,existing_id,is_effective,versions,can_reregister}`，漏existing_record。A仅看后面查询DTO可认为原资料不在预览结果中，B却按前文提供它；反过来B按后面完整返回清单实现又会使A页面无法展示原对象资料。

最小补充：将后面的返回对象也加入existing_record，确认无旧键时null；集中引用其唯一字段说明，减少两份DTO漂移。无须新建另一接口或改变数据模型。

## 已确认通过的接缝

- 根文档与主干均明确已采纳技术基线、方案A、同实体重登和不撤销UNDO；ASSUMPTION表示设计默认来源，不是可由各开发者任意改动的选项。未见一份文档要求方案A而另一份仍让开发者选择精确依赖。
- default的IMMEDIATE写事务与read的DEFERRED查询事务、同文件路径、显式using及事务内物化均已约束；命令资格读取不能逃到read连接。
- 版本字典、affected_ids、核心query DTO及完整BORROW例子可供独立页面开发者实现；同ID同摘要先返回收据再检查新版本，撤销不抹去原收据。
- 仅同一现实实体可复用旧ID重登、原快照保留、不能换人换册套ID均已固定；registration_preview解决原ID及当前版本取得路径，剩余仅上述字段表述和传输细节。
- requirements.txt是唯一安装入口，B集成依赖，A维护README，C核对三机验收；不另装SQLite服务、不复制venv、不把单机检查冒充三机通过，边界一致。
- 三机验收及评审机条件是运行就绪任务，人员工时影响排期；均未被混写为尚未决定的架构方案，也未被文档定稿冒充已执行。

修订后的通过只表示文档接缝闭合，不表示实现测试或课程门禁通过。
