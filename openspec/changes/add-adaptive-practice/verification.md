## Context

变更：add-adaptive-practice；依据27号设计及 alignment.md 中用户确认的调整。后端核心 `chemai-backend/app/services/adaptive_practice.py`，学生 `/practice`，教师 `/practice/manage`。

验证数据库均为pytest临时库或 `.tools/verification/practice-demo-*.db`，未升级、修改或读取正常业务数据库。迁移head从0004追加为0005，旧迁移未变。所有演示账号及真实模型输入均为合成数据。

## Validation

- 前端生产构建通过。24项Node前端回归检查通过，覆盖公式安全、已有工作台/诊断行为及新增练习深链接、前进后退。
- `node chemai-frontend/tests/practice-e2e.cjs` 浏览器完整流程通过：自主练习、断网保存失败输入保留、保存后刷新恢复、错题反馈、下一题、375px无横向溢出、主观题教师复核、内部原因隐藏、教师预览与发布；无pageerror。结果见 `evidence/browser-result.json`。
- 真实DeepSeek四题型生成及三类主观题批改/教师确认流程通过，独立命令 `PRACTICE_REAL_VERIFY=1 python -m pytest tests/test_practice_real.py -q -x`；结果见 `evidence/real-model-result.json`。常规pytest默认跳过该外部调用用例。
- 首次完整回归发现6项旧测试写死head=0004的断言，已更新为0005；其后的完整回归456项通过、1项真实模型用例按预期跳过。最终新增用例与回归结果在交付前补充如下。
- OpenSpec严格校验通过；diff空白检查通过。

最终结果：完整后端回归461项通过、1项真实模型按预期跳过；随后补充的注入/反馈隔离与多标签/legacy expression两项也通过，练习专项合计32项通过。真实模型单独执行1项通过（四题型，41.50秒）。前端24项通过、最终生产构建通过、包含断网保存的浏览器流程通过。已有1条第三方Starlette/AnyIO弃用警告，无测试失败。

## Scenario Coverage

下表对应全部33个规格场景；测试名均位于 `chemai-backend/tests/test_practice.py`，真实调用位于 test_practice_real.py，界面验证位于 practice-e2e.cjs。涉及现有认证和公式的基础契约同时运行原有回归。

| 能力/场景 | 验证依据 |
| --- | --- |
| 自主练习选择教师 | choice_flow_recovery_and_mastery；浏览器自主开始 |
| 越权和失效关系 | publish_and_permissions；direct_cross_school_models_rejected；public_practice_shell_but_protected_api |
| 无历史诊断 | zpd_boundaries；choice_flow_recovery_and_mastery |
| 题库不足 | choice_flow_recovery_and_mastery；candidates的临近难度排序及理由投影 |
| 无题或中途耗尽 | empty_finish_and_failed_generation；model_network_retry_is_bounded；主动结束仍保留已答记录 |
| 正确率驱动调档 | zpd_boundaries；choice_flow_recovery_and_mastery |
| 主观题尚未确认 | subjective_review_and_reversal；浏览器待复核报告 |
| 推荐理由可核对 | weak_points_and_barrier_strategy；legacy_expression_and_multi_tag_weakness；浏览器题目说明 |
| 切题刷新和保存失败 | 浏览器断网草稿/刷新；void_source_and_draft_conflict |
| 重复与并发提交 | idempotent_submit_and_concurrent_next |
| 请求未答题报告 | choice_flow_recovery_and_mastery；generated_warning_requires_teacher |
| 已展示题目被硬拦截 | void_source_and_draft_conflict |
| 提前结束且仍有待批改 | subjective_review_and_reversal；empty_finish_and_failed_generation；结束结算分母逻辑 |
| 改分不污染其他历史 | wrong_contributions_preserve_exam_history；subjective_review_and_reversal |
| 生成成功或失败兜底 | generated_warning_requires_teacher；blocked_feedback_and_invalid_generation；真实四题型；浏览器缺配置兜底 |
| 复核更新掌握率 | subjective_review_and_reversal；teacher_revision_and_mastery_do_not_touch_diagnosis |
| 正确与非法选择 | choice_flow_recovery_and_mastery；idempotent_submit_and_concurrent_next；输入模型拒绝非ABCD |
| AI已返回建议 | worker_recovery_ai_validation_and_teacher_wins；真实主观题 |
| 非法模型输出 | invalid_ai_grade；blocked_feedback_and_invalid_generation |
| 提交后重启 | worker_recovery_ai_validation_and_teacher_wins（重建worker执行入口及过期租约恢复） |
| AI不可用但教师可批改 | subjective_review_and_reversal；浏览器无配置人工复核 |
| 两窗口复核冲突 | subjective_review_and_reversal（同版本再次提交409） |
| 其他教师请求复核 | publish_and_permissions的会话权限矩阵；review入口同一answer_guard |
| 迟到复核及改分 | worker_recovery_ai_validation_and_teacher_wins；subjective_review_and_reversal |
| 答案中注入指令 | injected_answer_stays_data_and_blocked_ai_feedback_stays_private |
| 反馈含已验证化学硬错误 | injected_answer_stays_data_and_blocked_ai_feedback_stays_private |
| 明确发布并分别选题 | publish_and_permissions；浏览器预览发布；开始时逐学生parameters独立计算 |
| 空题源或范围变动 | empty_finish_and_failed_generation；publish_and_permissions（关系撤销） |
| 双击发布和重复开始 | publish_and_permissions |
| 自主练习进入负责教师队列 | 浏览器师生独立会话及复核；教师进度/待复核查询 |
| 过滤分页和权限撤销 | publish_and_permissions；sessions/reviews分页与任教过滤；浏览器列表筛选 |
| 诊断带入薄弱知识点 | DiagnosisWorkbench真实诊断链接、URL编码/表单预填；weak_points_and_barrier_strategy |
| 移动端刷新作答页 | 浏览器375px截图、草稿刷新；practice-navigation.test.js |

额外可靠性验证：worker_limits_two_model_calls、review_transaction_rolls_back_on_projection_failure、migration_downgrade_protection，覆盖两调用并发限制、事务回滚、旧错题/复习计划迁移及新数据降级拒绝。

## Evidence

- `evidence/student-wrong-answer.png`：单选错误反馈及解析。
- `evidence/student-mobile-completed.png`：375px完成状态与知识掌握记录。
- `evidence/teacher-review.png`：主观题建议/正式分、内部原因和学生反馈分离。
- `evidence/teacher-published.png`：预览确认后的布置记录。

## Limitations

真实模型验证是接口和生命周期验证，不是化学内容准确率认证。实测生成样本出现过标准答案与解析不一致、AI建议分不合理；现有四维规则无法完全检测这些语义错误，因此本轮四道真实生成题均保持warning并经过显式确认路径，主观题始终由教师最终复核。教师实际使用时应逐题核对，不能把自动化验收中的合成“确认”操作视为真实人工教研审核。

数据量与难度不同的两次正确率仅供参考；30题窗口平滑短期波动，单题对错不保证立即跨档。全主观题在教师未确认前维持最近已确认水平。练习不改变既有教师诊断修订，不承诺IRT/BKT能力估计或内容准确率。

新worker单实例最多2个模型调用，与诊断worker分开；多实例部署前需重新配置总预算。本期文本作答，不含OCR、附件或间隔复习调度。未提交题与受限题的内容按学生白名单投影；已交付到浏览器的旧内容无法远程撤回。
