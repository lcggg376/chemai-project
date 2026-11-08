# 障碍诊断引擎验收记录

日期：2026-11-07。变更：add-barrier-diagnosis-engine。依据用户本轮四类/自动诊断/推荐/热力图需求、26号设计及PRD M8的22个规则主题。26号原文只有旧三维，YAML和fusion-v1是用户明确授权补齐的设计；旧数据保留，无猜测映射。原需求父目录路径不存在，读取工作区内4.产品设计/26对应文件。

## 现有代码与差距核对

| 初始状态 | 本次处理 |
| --- | --- |
| 已有ExamRecord、StudentAnswer、考试快照、教师权限 | 复用已有服务器成绩；新增完成登记和自动任务，不接收学生自报分数 |
| 旧concept/reading/expression画像及Diagnosis | 保留字段、Enum和接口；独立新增四维画像、AnswerDiagnosis与审计 |
| 无22条规则、YAML或明确融合公式 | 新建严格YAML、22条受条件约束规则及可测试fusion-v1 |
| 无诊断服务、队列或页面 | 实现services/diagnosis.py、/api/diagnosis、持久worker和Vue /diagnosis |
| App仅教师工作台 | 允许学生仅进入本人诊断，教师原页面保留 |
| 无完整考试作答/批改系统 | 仍未实现；本次完成事件明确依赖已有完整判分记录，页面不伪造演示成绩 |

## 自动化结果

在项目便携环境运行：

- 后端：`python -m pytest -q --tb=short`，431项全部通过（含1项上游Starlette弃用提示，无失败）。完整结果见本机 `.tools/verification/diagnosis-backend-tests.txt`。诊断专项58项，包含22个规则参数化案例，每例含正例、正确例、否定包装和无关标签。
- 前端：`node --test tests/*.test.js`，18项全部通过；包含原公式、忙碌锁定、历史导航和焦点测试。
- `npm run build` 通过（最终index-Dns_FhsW.js）；`git diff --check` 无空白错误。
- `openspec validate add-barrier-diagnosis-engine --strict` 通过。
- 测试全部使用临时库；0003旧库升级、旧值保留、完整降级回升、失败回滚、metadata一致性和有损降级拒绝均通过。旧测试中写死的head版本由0003更新到0004，原迁移未改。

## 18个规格场景映射

所有后端用例位于 `chemai-backend/tests/test_diagnosis.py`，前端位于 `chemai-frontend/tests/`。

| 能力 / 场景 | 实际验证依据 |
| --- | --- |
| learning：访问与旧数据 | test_record_permissions（5种身份）、test_diagnosis_persistence_and_legacy_untouched、test_override_revision_and_student_redaction |
| learning：22条正反例 | test_all_22_rules_positive_and_negative ×22；非法配置拒绝测试；YAML只看知识点匹配的学生表达/选中项 |
| learning：遗忘与无证据 | test_forgetting_needs_history_and_calculation_needs_work、test_missing_evidence_never_calls_model |
| learning：融合边界 | test_fusion_boundaries_conflict_and_tie，0.78/0.54/平票和0.7/0.8边界 |
| learning：模型失败和快照变更 | test_model_failure_falls_back_without_fabrication、test_prompt_adapter_and_bad_json、test_model_timeout_and_untrusted_instruction_are_data、test_hard_blocked_advice_is_not_published、test_snapshot_is_exam_copy_and_changed_source_invalidates_report |
| learning：分母与强弱 | test_knowledge_counts_deduplicate_and_do_not_invent_samples（4/6及空数据），真实页面0%、50%、100%、样本数及趋势回读 |
| learning：推荐权限和空候选 | test_recommendation_excludes_exam_and_redacts_answers（跨校/原题排除）、原空题库无候选，真实4题推荐及学生脱敏JSON |
| learning：配置与覆盖竞争 | test_config_strict_and_per_teacher、test_override_revision_and_student_redaction、test_teacher_override_during_call_is_preserved、test_empty_auto_run_preserves_teacher_override；真实阈值2、教师复核与审计回读 |
| learning：重复与旧返回 | test_diagnosis_persistence_and_legacy_untouched、test_expired_lease_and_source_changed、test_late_model_result_cannot_commit_after_change ×4 |
| automation：考试完成 | test_completion_idempotent_and_cannot_accept_grades、test_incomplete_student_report_hidden；浏览器学生点击完成后自动4/4 |
| automation：重启与超过10条 | test_automatic_23_answers_and_five_call_limit、test_concurrent_claim_calls_model_once、test_worker_recovers_expired_persistent_job |
| automation：处理中数据或权限变化 | test_late_model_result_cannot_commit_after_change（来源/撤权/完成状态/令牌），test_result_transaction_rolls_back |
| automation：失败与补跑 | test_partial_retry_reuses_successful_results_and_get_has_no_calls，已成功结果不重复调用；GET只读取 |
| workbench：学生与教师进入 | diagnosis-navigation.test.js（直接访问、Back/Forward和学生隔离）；浏览器学生→退出→教师；/diagnosis公开HTML、API401测试 |
| workbench：无数据和详情 | diagnosis.test.js（文字热力图、请求错误不变成掌握结论），真实逐题理由、规则、置信度和推荐截图 |
| workbench：自动结果回读 | diagnosis.test.js（轮询卸载取消、迟到响应隔离、班级101人全页读取）；真实刷新后仍4/4完成 |
| workbench：推荐和冲突 | diagnosis.test.js（版本冲突保留原因）；后端学生无答案/内部审计；formula.test.js脚本及链接不执行 |
| workbench：键盘和窄屏 | dialogFocus回归（含异步触发器恢复），真实Tab/Escape后焦点恢复到“诊断历史”；375px scrollWidth=375、无横向溢出，见截图 |

## 真实DeepSeek与浏览器

使用本机已配置LLM环境，密钥/JWT未写入报告。浏览器使用browse技能，测试库为显式新建的 `.tools/verification/diagnosis-preview-*.db`，无业务学生数据。真实过程：学生登录→完成第3次考试→自动从0/4到4/4→刷新持久报告→退出→教师查看→保存阈值→教师覆盖→查看审计→学生响应脱敏。

[真实AI脱敏结果](evidence/diagnosis-real-ai.json)：4条均有模型响应，无provider错误；概念、计算、审题、遗忘各1条，3条fusion、1条llm，推荐4题。模型判断不是经统计校准的准确率。

[教师持久结果](evidence/diagnosis-teacher-result.json)：reading=1，origin=teacher，revision=2，1条覆盖审计，concept阈值2，旧三维0.4/0.3/0.3原样，原4条模型证据保留。[学生响应脱敏](evidence/diagnosis-student-privacy.json)确认events为空、无内部复核原因、推荐无答案解析。

截图已逐一打开检查：

- [学生报告](evidence/diagnosis-student.png)
- [热力图、四类和建议](evidence/diagnosis-heatmap.png)
- [学生375px](evidence/diagnosis-mobile.png)；[375px热力图](evidence/diagnosis-mobile-heatmap.png)
- [教师复核](evidence/diagnosis-teacher-review.png)

浏览器发现并修复：/diagnosis HTML认证拦截、班级统计请求代次互相覆盖/漏读后续页、异步弹窗关闭焦点落到BODY。最终原出题页显示手动录入及AI控件，题库页显示真实10题，前进后退不增加错误历史条目。最初401和未完成报告409属于已修复入口及预期完成前访问记录，不当作最终功能成功。

## 隔离与交付边界

可复现隔离演示脚本 `chemai-backend/scripts/diagnosis_demo.py` 已在8002启动验证；只允许 .tools/verification 下新.db，现有文件或业务路径均拒绝，不读取业务DATABASE_URL。演示数据只由显式命令创建，不混入正常空态。

本轮没有升级正常业务库、没有推送或归档。业务使用前停服备份，再运行start-workbench.ps1迁移0004并打开/diagnosis。完整作答/自动批改不在本次范围；推荐只展示题目，不包含新的练习作答流程。化学规则和LLM均有覆盖边界，未知/冲突/低置信保留教师复核。

完整API、融合规则、状态、迁移与演示操作见 `chemai-backend/docs/diagnosis.md`。
