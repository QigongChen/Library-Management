# 实验 A 统一补充复核

本次复核日期为北京时间 2026-12-12。使用一份参数化检查脚本，对 X、Y 的已验收源码执行相同的 16 类检查，另重跑各自原有测试。测试只使用隔离副本及临时文件数据库，原归档和主项目业务代码均未修改。

## 样本和评审阶段

| 对象 | 固定来源 | 取样阶段 |
| --- | --- | --- |
| X，实体册登记查询 | Git `0fc2d131151c67eb4044a79aafcd8248318c9ff9` | 已完成评审修正并人工验收的源码，包含公共 P1。 |
| Y，学生登记查询 | `Y-original-393adc54750c.zip`，SHA256 `484fc5358e718570c66f3ce4f5be7946156fc5f3ebf3a88e1c4b840837dd81bb` | 独立项目原验收交付，未包含主项目集成修正。 |
| 统一标准 | X 上述提交中的 TEAM-CONTRACT、project-context 及实验执行记录 | 使用当时已有的标准，不采用后续 E2/E3/E4 新需求。 |

本次是交付后的统一补充复核，由当前 Codex 会话执行。评审者已经读过已有发现和集成差异，因此不属于盲审、独立人工评审或原始首轮评审。X 已经经历正式评审修正，Y 仅经历原交付自审，两个样本的处理历史不同。不能把本次结果当作规划带来效率收益的因果证据。

脚本仅将实体字段、命令名、查询名和路由按 X/Y 映射，共用身份、事务、重复、重试及协议断言。字段上限按合同映射为 X 册号 64、Y 班级 64。两边的业务对象不同，该映射不表示任务难度完全相同。脚本及运行输出均保留，未通过项也完整归档。[检查脚本](reassess_xy.py)

## 逐项结果

| 编号 | 相同检查类别 | X | Y | 证据和判定 |
| --- | --- | --- | --- | --- |
| 01 | 去首尾空白、保留前导零、四表各新增一次 | 通过 | 通过 | 实际调用 execute，核对实体字段和四表计数。 |
| 02 | 必填与非文本输入拒绝、无副作用 | 通过 | 通过 | 空白与整数输入均拒绝，四表为零。 |
| 03 | 业务唯一键拒绝重复、不同编号允许同名 | 通过 | 通过 | 第二次重复不落库，不同编号可登记。 |
| 04 | 字面子串与 AND 组合过滤 | 通过 | 通过 | `%_` 按字面匹配，与精确编号条件同时生效。 |
| 05 | 匿名和缺失操作者拒绝 | 通过 | 通过 | 命令边界返回 AUTH_REQUIRED、OPERATOR_REQUIRED，无写入。 |
| 06 | HTML 登录保护和 CSRF | 通过 | 通过 | 匿名 GET 为 302，已登录无 CSRF 的 POST 为 403。 |
| 07 | 同号同内容重放、同号异内容冲突 | 通过 | 通过 | 返回原收据，改内容为 IDEMPOTENCY_CONFLICT，四表各一条。 |
| 08 | 收据写入失败时四表回滚及原号重试 | 通过 | 通过 | 注入 RequestReceipt 创建异常，四表回零，再以原号成功。该用例不声称覆盖 COMMIT 失败。 |
| 09 | 查询不从 default 读业务数据 | 通过 | 通过 | query 调用期间 default 查询数为零，明细可读。 |
| 10 | 公共分页封套和实体 ID 字段 | 通过 | 失败 | Y 封套多 pages、缺 today，断言在封套处失败。其 id 与 student_id 差异另由源码确认。 |
| 11 | 支持 page_size、越末页为空列表 | 通过 | 领域异常 | Y 拒绝 page_size，后续空页断言未执行。源码另确认越末页会拒绝。 |
| 12 | 新登记有效标志及 after_fields 快照 | 通过 | 属性异常 | Y 模型没有 is_effective，快照断言未执行。源码另确认 after_fields 仅三字段。 |
| 13 | 重复登记使用统一 INVALID_INPUT／409 | 通过 | 失败 | Y 使用 DUPLICATE_STUDENT／409。 |
| 14 | trim 后合同上限及上限加一拒绝 | 通过 | 失败 | Y 允许 65 字符班级，原实现上限 100。 |
| 15 | 浏览器业务字段不以 maxlength 截断原始输入 | 通过 | 失败 | Y 的业务字段 widget 带 maxlength。检查证明存在浏览器原始长度限制，未模拟具体浏览器粘贴行为。 |
| 16 | HTML 查询拒绝未知筛选参数 | 通过 | 失败 | Y `/students?unknown=x` 返回 200，X 返回 400。 |

X 为 16/16，Y 为 9/16。Y 的 7 个未通过检查包含 5 个断言失败、2 个被测代码异常。原有测试 X 101 项、Y 81 项均通过。各次运行的实际耗时、环境、退出码、逐项结果和来源指纹见 [机器结果汇总](reassessment-summary.json)、[X 原有测试](X-original-suite-2026-12-12.txt)、[Y 原有测试](Y-original-suite-2026-12-12.txt)、[X 统一检查](X-uniform-checks-2026-12-12.txt)和 [Y 统一检查](Y-uniform-checks-2026-12-12.txt)。原测试集数量和耗时不作为组间优劣指标。

## 去重发现与规则映射

| 根因 | 涉及检查 | 原 Y 代码位置 | 标准和影响 |
| --- | --- | --- | --- |
| F1 查询协议分叉 | 10、11 | `students/policies.py` 45～69 行、`models.py` 11 行 | 当时 TEAM-CONTRACT 查询合同要求 today、student_id、page_size 和统一分页。Y 使用另一套封套、顺序及越界处理。计一个协议根因，不把每个键算成独立违规。 |
| F2 缺有效状态及其恢复快照 | 12 | `students/models.py` 4～15 行、`policies.py` 40 行 | 当时合同要求学生 is_effective，并在建档快照保留相关业务字段。关联 AD-4 的恢复数据模型，尚未实施撤销功能本身不计为缺陷。 |
| F3 错误码分叉 | 13 | `students/policies.py` 35～37 行 | 当时合同用 INVALID_INPUT 统一业务重复。HTTP 409 本身正确，差异为机器可读错误码。 |
| F4 班级长度不一致 | 14 | `students/policies.py` 6 行、`models.py` 5 行 | 当时合同上限 64，Y 自身约定 100。后来找回的原始口述需求没有指定班级长度上限，因此这是与主项目合同的差异，不据此认定违反 Y 的原始提示。 |
| F5 浏览器和服务端长度口径不一致 | 15 | `students/forms.py` 6～9 行 | 浏览器限制原始长度，服务端 strip 后校验。与 X 历史 maxlength 发现同类，按一次根因记录。 |
| F6 HTTP 查询适配器丢弃未知字段 | 16 | `students/views.py` 83～89 行 | 当时合同要求未知过滤字段 400。Y 只传已知字段，导致 query 的未知参数保护未覆盖 HTTP 入口。 |

因此，本次抽查确认 Y 有 6 个去重根因，X 在上述检查范围没有未通过项。该数字不是原始全量上下文违规次数。只有 F2 明确映射 AD-4，其他项为接口或输入合同差异，不强行计为 ADR 冲突。主项目已在 Story 1.4 集成及后续开发中作修正，本次不回写原 Y 源码。[既有集成差异](../story-1-4-contract-notes.md)

原有测试提供各自并发、迁移、重启及公共服务的覆盖，本次 16 项并未重新设计同口径并发、COMMIT 失败或跨日专门实验。借阅状态投影暂缺、路由不同和未来故事能力未实现也未额外计入本次根因数。

## 对课程五项度量的补充

| 课程指标 | 本次能补充的内容 | 仍不能取得的内容 |
| --- | --- | --- |
| 会话轮数 | 后续已找回 Y 原会话：截至验收 6 次用户输入，交付后咨询 1 次；批准实施至首次交付额外输入 0 次 | 文字归档完整，两张图片仅保留原路径。X/Y 环境准备及排障范围不同，不能由轮数差推断效率收益。 |
| 首轮评审通过率 | 新增已验收源码在统一补充检查中的 X 16/16、Y 9/16 | 原始 Y 首轮独立评审没有留存，补测不能替代该历史指标。 |
| 上下文违规次数 | 同一清单中 Y 的 6 个去重根因，保留检查范围；原始口述现已见可见对话归档 | 可见文字不等于全部运行上下文，本次清单也不是全量审查，无法认定其违反原始提示的历史总次数。 |
| ADR 冲突次数 | F2 与主项目 AD-4 有明确关联 | 不据此填写历史全量 ADR 冲突次数，不把协议差异全部算作 ADR 冲突。 |
| done 后返工故事数 | 保留原交付、集成修正和本次复核三个阶段 | 缺原始观察期和事件记录，本次补测未修改原 Y，不能倒填历史返工数。 |

可支持的结论为，共享合同能暴露独立交付与集成要求的具体不一致。当前证据无法量化规划节省时间或证明规划导致通过率提高。2026-12-12 后续已找回 Y 原会话并核对来源、时间、7 轮输入及模型上下文，7 条均记录 `gpt-6.1-sol / high`；原件未改，文字归档不包含图片副本、系统指令或工具内容。此项来源补充不改变本次 16 项检查及原测试输出，也不能补造原始首轮独立评审。[Y 会话来源状态](Y-conversation-source-status.md)与 [可见对话](Y-original-visible-conversation.md)

## 复现

在仓库根目录使用项目指定 Python 3.14.11 环境，安装 requirements.txt，保持 SQLite 3.50.4 以复核本次目标环境。执行以下 PowerShell 命令，测试自身创建临时数据库。已有同名目录时应选新的复核目录，避免混入既有文件。

```powershell
New-Item -ItemType Directory -Force .local/experiment-A-reassessment
git archive --format=zip --output=.local/experiment-A-reassessment/X.zip 0fc2d131151c67eb4044a79aafcd8248318c9ff9
Expand-Archive .local/experiment-A-reassessment/X.zip .local/experiment-A-reassessment/X
Expand-Archive _bmad-output/implementation-artifacts/experiment-A-evidence/Y-original-393adc54750c.zip .local/experiment-A-reassessment/Y
.venv/Scripts/python.exe _bmad-output/implementation-artifacts/experiment-A-evidence/reassess_xy.py --group X --source .local/experiment-A-reassessment/X
.venv/Scripts/python.exe _bmad-output/implementation-artifacts/experiment-A-evidence/reassess_xy.py --group Y --source .local/experiment-A-reassessment/Y
```

Y 的预期复现结果为退出码 1，保留以上 7 个未通过项。它表示原归档与统一标准存在差异，不表示当前主项目回归失败。检查原测试时进入对应源码副本，使用同一解释器运行 `manage.py test --verbosity 2`。
