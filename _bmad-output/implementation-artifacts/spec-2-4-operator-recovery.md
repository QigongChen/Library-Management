---
title: 'Story 2.4 补齐管理员并发停用后的请求恢复'
type: 'bugfix'
created: '2026-12-12'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
baseline_commit: 'c4cf94f5fbe1886e085f68e40fb47f71aed93f7f'
story_key: '2-4-归还图书并登记破损修复'
context: ['_bmad-output/project-context.md', '_bmad-output/implementation-artifacts/epic-2-context.md']
---

<frozen-after-approval reason="用户要求继续完善2.4，沿用既有身份及原号恢复合同">

## Intent

归还和修复提交的身份预检查通过后，候选若在表单验证前停用，首个失败页应立即允许补选有效管理员，保留原请求号、资源版本和业务输入。当前页面需额外失败一次才进入补选。复用现有 OPERATOR_REQUIRED 恢复路径，覆盖两种提交及补选后更正破损备注的流程，并核对完整回归和验收记录。

</frozen-after-approval>

## Implementation Notes

- 调查发现现有 Story 2.4 已实现且标记 done；本轮仅修复已复现的错误恢复边界。无未决意图、迁移、演示库变更或外部副作用。
- 预期修改 `loans/views.py`、`loans/tests/test_return_repair.py` 和 2.4 验证记录；不增加公开接口。
- 修复前临时测试在独立文件库复现：首次失败响应 400/INVALID_INPUT，只含失效 operator_id 隐藏域，无补选下拉。原有 7 项定向测试通过。
- 本机实际 Python 3.14.8、Django 5.2.20、SQLite 3.53.1；本轮结果与旧机器的验证分开记录。
- `confirm_operation` 在表单返回管理员字段错误时转入现有 OPERATOR_REQUIRED 路径；不变更写事务、身份快照及幂等规则。
- 新增归还、修复、共用续借入口三项测试：模拟预检查后停用，解析实际补选候选，验证有效候选可选、停用候选被排除且不预选；保留原号、版本和业务输入，补选后正常提交及重放。
- 全套 `manage.py test --noinput --verbosity 1`：191 项通过，141.639 秒。其后仅补强测试；最终 `manage.py test loans.tests.test_return_repair loans.tests.test_renew --noinput --verbosity 1`：21 项通过，17.446 秒。最终测试集合共 192 项，未将这两次运行相加或声称已全量运行 192 项。
- `manage.py check`、`manage.py makemigrations --check --dry-run`、`uv --no-cache pip check --python .venv/Scripts/python.exe` 均通过。测试使用临时库；未执行新的人工浏览器验收。Story 2.4 沿用上游已有 done 状态，不将旧验收冒充本轮验收。
- 无新增数据迁移；本轮未执行演示库迁移或业务写入。沙箱曾阻止工作流快照生成/读取和测试子进程的临时目录访问，提权重试后成功；虚拟环境无 pip，改用 uv 完成只读依赖检查。

## Review Triage Log

| 发现 | 判定与处理 |
| --- | --- |
| 共用确认函数也影响续借，缺少该入口的停用恢复验证 | low / patch：补充真实 CSRF 表单提交与原号重放，确认同笔仅续期一次及操作者快照。 |
| 补选控件断言未核对具体候选和默认选择 | low / patch：解析实际 operator_id 下拉选项，只允许空项及另一有效候选，确认没有预选有效管理员。 |
| 缺少本轮回归结果及验证记录更新 | medium / patch：记录实际环境、全套和最终专项的不同集合与结果，并在主验证记录追加本轮证据。 |

本轮启用 oneshot 配置的 Blind Hunter；三项发现均已核实并修正，无延期项。完整业务的初次验收记录保持历史身份。

审查者随后逐项复核三项修正，确认均已解决，无阻断；验证记录没有混淆全量与专项的测试集合。
