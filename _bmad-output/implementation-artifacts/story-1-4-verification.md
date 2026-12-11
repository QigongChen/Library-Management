# Story 1.4 主项目集成验证

2026-12-11，基线 `0fc2d131151c67eb4044a79aafcd8248318c9ff9`。自动验证完成，状态 review，等待用户在主项目人工验收。E1保持in-progress。未提交、未推送Git；未升级演示数据库，未修改原Y目录或公共核心P1。

## 实际结果

以 `.venv/Scripts/python.exe` 执行 pip check、manage.py check、makemigrations --check --dry-run，全部通过。首轮集成132项通过，用时104.263秒，输出见 [首轮测试证据](experiment-A-evidence/story-1-4-integration-test-output.txt) 和 [检查记录](experiment-A-evidence/story-1-4-check-output.txt)。完成独立评审修正后，父流程重新执行上述全部检查与完整测试，最终 **137项全部通过，用时106.676秒**，其中学生36项、既有101项；见 [最终独立验证原始输出](experiment-A-evidence/story-1-4-final-verification-output.txt)。Python3.14.11、Django5.2.20、SQLite3.50.4，Windows AMD64。此为本机结果，不证明三机或离线安装通过。

第一轮学生测试26项中25项通过，1项失败：新测试仍查询copies，未触发Student并发写夹具。修正为students并清理证据名称，补齐分页、故障、归档及升级验证后，最终全套132项通过。此为集成实现阶段修正，不属于Y原始首轮独立评审。makemigrations生成0002成功，自动调用的可选black启动器曾返回WinError5；未影响迁移生成，后续漂移检查通过。

## 七项AC及合同边界

| AC | 自动验证及证据 |
| --- | --- |
| 1.4.1 | 有效学生、version1、前导零、UTC操作者快照、原始input与规范字段after快照、结构化资源关联、成功收据同事务；真实HTML登记303到已有requests收据 |
| 1.4.2 | 同班同号（含失效记录）409 INVALID_INPUT、无额外写入；同名异号、跨班同号独立登记 |
| 1.4.3 | 空白、64/32/100上限、非字符串及未知输入；字段级400，无部分写入；加边缘空白的满长表单可提交 |
| 1.4.4 | 班级/学号精确、姓名字面子串、AND、前导零、有效记录筛选；封套与字段合同、id降序；默认20/上限100/越末页空；真实下一页/上一页链接保留筛选与page_size |
| 1.4.5 | 实际query和HTML注入借阅事实：ACTIVE两笔、RETURNED/LOST/VOIDED排除，到期当日不逾期、北京时间次日逾期；当前生产无Loan为0/false |
| 1.4.6 | 匿名/过期/退出cookie重放、直接服务身份、CSRF、身份优先、同会话双窗口；Student/Operation/Resource/Receipt各阶段失败整体回滚，同号重试；表单DB故障无DB查询失败页，保原值/UUID；只有SQLite BUSY/LOCKED返回503，其他DB错误500 |
| 1.4.7 | 临时文件库、两个独立线程连接竞争同班同号，恰一303、一409，最终一学生/操作/资源/收据；同UUID返回同收据，异内容/身份/版本冲突 |

五秒写锁与提交BUSY均实际等待后回滚，释放后同号成功；单只读快照内计数/列表不混读并发插入。并发输出保存实际输入、固定时钟、两个响应和最终计数。真实HTTP进程重启后学生、收据和会话持续有效，注销后重启原cookie不能读图书或学生；图书重启测试也保留。

## 归档和迁移

64个允许文件与zip摘要逐一核验，现有原Y源码SHA256也一致；Y原始0001迁移字节保留，新增0002调整班级长度并添加is_effective。原始交付说明不改，见 [Y原始说明](experiment-A-evidence/Y-original-delivery.md) 和 [清单](experiment-A-Y-source-manifest.json)。Y原报告81项/44.676秒未重跑，不能当本轮结果。

升级测试在临时文件创建只有主线auth/accounts/sessions/library_core/catalog迁移的基线，使用REGISTER_COPY写入图书和身份/操作/资源/收据。SQLite backup至副本后执行全部迁移，各原表逐行相同，源库SHA256不变；副本学生表可写，源无学生表；另一个临时空库迁移通过。没有导入Y运行库，也没有改演示库。

## 独立评审与最终复核

三路独立评审加父流程检查共记录13条发现（含一条相同GET根因的重复），逐条判定与处置见 [规格的Review Triage Log](spec-1-4-integrate-students.md)。全部完成补丁，无延期项；这是主项目集成阶段的评审，不回写为Y原始首轮评审。

修正GET候选读取故障的错误边界和原条件查询恢复；重试表单固定原业务值、UUID和管理员，保留重复/未知字段以免把原无效输入变有效，并提供无需查询数据库的收据入口。使用真实CSRF解析并提交失败页的实际表单，验证四表只写一次；修正学生/图书收据与错误页的对应导航。定向测试曾有一项对QueryDict跨字段顺序的过严断言，改为核对多值映射及每字段重复值顺序，补测通过；保留 [修正阶段原始输出](experiment-A-evidence/story-1-4-review-fix-output.txt)。父流程最终137项包含所有新增用例且无跳过。

新增临时已填充students.0001升级验证，确认0002保留学生ID、版本、姓名、班级和学号，is_effective默认true；原100字符班级不被截断，新登记仍严格执行64字符限制。原始zip继续按字节SHA256验证，工作树迁移按规范化行尾文本比较，避免Git检出换行差异导致误报。回归不读取开发机外部Y目录；本轮另行完成64文件来源校验，见 [独立来源检查](experiment-A-evidence/story-1-4-parent-provenance-check.txt)。

## 人工验收步骤（尚未执行）

以下步骤用于主项目验收；原Y组的人工验收不会自动替代这次联调。

1. 停止旧服务并备份 `.local`；在PowerShell仓库根目录执行 `.venv\Scripts\python.exe manage.py migrate --database default`，按README初始化共用账号/模拟候选（已有账号不会重置），执行 `.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload`。
2. 打开 `http://127.0.0.1:8000/login` 登录。首页可分别进入图书和学生；查询原图书并登记独立模拟册，确认原功能正常。
3. 在学生页登记“ 一班 / 007 / 模拟同名 ”并显式选择管理员。核对303后的统一收据有学生编号、请求号，返回列表显示已trim且学号007。
4. 新请求登记同班007被拒，同班008同名、二班007同名允许。分别按班级/学号精确、姓名片段与组合筛选，确认同名不会混淆。空白/超长输入不得产生学生或收据。
5. 复制两个窗口，分别显式选择两个管理员并登记不同模拟学生；审计快照各自正确。无管理员或CSRF应拒绝。借阅功能未提供，普通列表在借为0、无逾期；逾期真实接入留E2。
6. 原失败请求保留输入与UUID。对于不确定结果先点“查询本次是否已成功”，未查到仍用原号重试；同号同内容返回旧收据、异内容冲突。只在独立新登记时使用新请求。
7. Ctrl+C后同命令重启，核对学生和图书/收据仍可查询；退出登录后返回受保护学生、图书及收据均引导登录。用户明确确认主项目人工验收通过之前，不将Story1.4或E1标done。

## 交付边界

仅登记查询，不开发E2/E3或学生账号/额外隐私。E2须在已有read快照内将真实Loan事实批量接入 `loan_projection_source` 并复验；当前投影夹具不冒充借还实现。原Y与本次集成修正分开记录；实验比较缺失项及控制限制见 [实验记录](experiment-A-run-record.md) 和 [合同调查](story-1-4-contract-notes.md)。
