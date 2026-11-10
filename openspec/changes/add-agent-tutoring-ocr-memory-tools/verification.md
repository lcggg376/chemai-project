# 辅导、OCR、记忆与报告验收

日期：2026-11-10。基线9c6b563、迁移0013。按用户最新确认撤回update_student_profile，使用29号§3.7/§9的两个只读memory工具；保留其余12项与额外确认的save_grading_results，共15项合同。没有新增辅导画像、知识条目、浏览器/文件工具、家长报告发送或完整教师聊天平台。

## 工具与服务映射

合同：`content_contracts.py`；角色/限次：`content_registry.py`；实际账号/消息/运行上下文：`content_access.py`。这些文件均在`chemai-backend/app/agent/tools/`。

| 工具 | 实现/复用服务 | 验证 |
|---|---|---|
| chemistry_tutor | tutoring，原context.resolve/Provider | Teacher教研/Student提示、500/800长度、旧query |
| simulate_experiment | tutoring，结构化Provider结果 | 完整模拟、条件不足澄清、模拟标记 |
| balance_equation | tutoring→agent_equations→原audit解析/四维规则 | 精确分数求解、最小整数、完整守恒/不支持范围 |
| explain_concept | tutoring | 解释、最多两例、检查问题、失败真实 |
| draw_molecule | tutoring | 文字结构、异构歧义、名称公式一致性及待核对 |
| step_by_step_solve | tutoring、TutoringState | 六专题+通用四步，消息/版本CAS、完成自检不改掌握 |
| scan_answer_sheet | ocr_tools→ocr_pipeline/ocr_content | 真实任务、幂等识别、私有批次、失败/取消 |
| grade_handwriting | ocr_tools→ocr_agent.prepare_action/start_grading | 点击后任务、建议不当正式分数 |
| extract_formula | ocr_tools→原OCRPage/OCREvidence | 页版本、带电荷原文、证据/低置信度、无额外OCR |
| save_grading_results | ocr_tools→OCRAction→原publish_batch/publish_one | 逐题复核、教师确认、逐份原子写入及恢复 |
| summarize_session | memory_reports、SessionSummary | 本人成功内容、有界来源、独立摘要，不写画像 |
| memory_student_get | memory_reports→agent_learning.diagnosis_history/原正式计划与证据 | 最近5条有权有效诊断、active计划、角色隔离缓存 |
| memory_teacher_get | memory_reports→AsyncSqliteStore已保存preferences | 本人白名单、未配置空态、不补造/不输出秘密 |
| generate_parent_report | memory_reports→安全事实/report_validation | Teacher范围预览、数字有依据、无通知/发布副作用 |
| weekly_digest | memory_reports→角色证据/原week_window | 完整北京时间周、Student/Teacher/Parent投影 |

学生旧ToolResult/SSE与教师旧Result/持久ToolRun分别适配。当前目录Teacher27、Tutor14、Parent4、Student19，包含旧工具及已存在的六个学生专项别名。两个记忆工具不调用模型，Student仍最多4次工具执行。工具卡使用中文标题，canonical正文只呈现一次。

## 逐规格场景映射

下列省略test_前缀的函数位于`tests/test_content_tools.py`；OCR用例位于`tests/test_content_ocr.py`，迁移另列。

| 规格场景 | 证据 |
|---|---|
| 工具选择与角色伪造 | content_role_contracts_and_no_profile_writer：逐persona精确集合、API Tutor目录、Parent提升403、额外身份/approve拒绝 |
| 尚未作答和教研模式 | unopened_current_question_only_prompts_without_model；teacher_content_generation_and_models_are_honest；不输出源答案、不调用模型代劳 |
| 概念材料和模型失败 | teacher_content_generation_and_models_are_honest；原test_agent/Provider协议与不可信材料边界回归 |
| 四步引导与重放 | four_steps_real_turn_versions_and_no_formal_updates；actual_student_sse_steps_forced_summary_and_reconnect；包含自检完成、重复不推进 |
| 更换题目和跨会话引用 | four_steps_real_turn_versions_and_no_formal_updates，来源/本人对话验证；late_model_after_cancellation_cannot_advance |
| 实验现象与条件不足 | experiment_molecule_and_student_lengths；完整结构、clarification不预设反应；浏览器Tutor模拟 |
| 常见分子方程式 | exact_balance_and_audit四例，2:1:2及两侧计数，审核warning保留 |
| 无法支持或无唯一配平 | balance_rejects_partial_or_ambiguous六例，离子/缺物质/无解/多解/括号/混入文字 |
| 指定名称与异构歧义 | teacher_content_generation_and_models_are_honest；experiment_molecule_and_student_lengths，C2H6O候选、名称公式冲突 |
| 旧调用与流式重连 | actual_student_sse_steps_forced_summary_and_reconnect；旧test_agent/test_student全量回归；canonical不再模型改写、续读不重文 |
| OCR跨账号或已撤销任教 | OCR的ocr_read_scan_formula_scope_and_no_fake_success；原test_ocr权限/取消/晚到结果回归；旧观察重查 |
| 重复扫描及供应商失败 | 同上：start同call重放不重复任务、无供应商真实失败、saved=0 |
| 已发布或版本变化 | OCR的cancel_expire_and_material_version_fence；原test_ocr识别/发布状态机回归 |
| 公式证据与歧义 | OCR的ocr_read_scan_formula_scope_and_no_fake_success：H2O、SO4^2-原文保留，未就绪、待核对且不新增任务 |
| 批改动作确认与人工复核 | OCR的grade_requires_click_and_stays_suggestion，点击前无grade任务、建议生成后正式作答数量不变 |
| 缺项与陈旧确认 | OCR的cancel_expire_and_material_version_fence、old_pending_card_requires_new_scope_confirmation；原publishable/修订拒绝回归 |
| 明确确认及诊断联动 | OCR的agent_save_is_explicit_and_concurrent_idempotent，保存前0 Publication，并发后1记录/1 Publication/1诊断任务；浏览器实际逐题复核和点击保存 |
| 部分保存和重放 | OCR的partial_publish_crash_recovers_same_records，首份提交后模拟进程中断，原ID不变、租约恢复最终两份，无重复尝试 |
| 他人材料和家长范围 | content_role_contracts_and_no_profile_writer、summary_is_owned_bounded_and_never_profile、recent_five_formal_memory_active_only_and_parent_epoch，跨账号/epoch撤销 |
| 正式记录更新后读取 | recent_five_formal_memory_active_only_and_parent_epoch；浏览器个人计划实际启用后新对话读到active ID，draft不当当前 |
| 偏好缺失与越权引用 | student_and_teacher_memory_scope_cache_and_no_model；saved_teacher_preferences_projection_and_preview_numeric_failure，空态/真实配置、密钥及外班过滤 |
| 总结与长会话 | summary_is_owned_bounded_and_never_profile，120字符节选、≤200摘要、同来源一次模型调用；浏览器键盘按钮/刷新 |
| 无材料及不确定模型结果 | empty_and_invalid_summary_never_persist_fake_success，无材料零模型调用，超长无效结果零摘要落库；原中断/预算回归 |
| 对话推测与正式证据隔离 | summary_is_owned_bounded_and_never_profile、four_steps_real_turn_versions_and_no_formal_updates；画像内容/作答数保持，注册表无写画像工具 |
| 缓存故障与撤销 | student_and_teacher_memory_scope_cache_and_no_model、recent_five_formal_memory_active_only_and_parent_epoch；磁盘故障database_fallback、改计划basis变化、删源只失效摘要 |
| 已绑定家长但仅生成 | report_preview_no_notifications_and_stale_basis：NotificationEvent/WeeklyReport不变；浏览器预览sent=false |
| 无数据或依据变化 | report_preview_no_notifications_and_stale_basis、saved_teacher_preferences_projection_and_preview_numeric_failure：改分409、999题/99%无依据拒绝、保留facts |
| 周界、样本和角色差异 | digest_complete_beijing_week_boundaries_and_student_scope：固定2026-11-10、起点纳入/终点排除；原Parent/管理周报跨角色/pending/绑定回归 |
| 请求重放与未知外部结果 | 同源摘要一次模型调用、Teacher持久执行器/原StudentRun回执与中断测试；正式保存动作ID和租约恢复，不自动再付费 |

## 数据与迁移

0014仅新增三张派生内容表及OCRAction租约字段，无学生画像表和新依赖。`test_content_migration.py::test_0014_preserves_old_dialogue_ocr_plan_and_parent_versions` 在含旧对话、消息、活动个人计划、OCR批次/旧pending卡、已发布Parent周报及原学情的0013隔离库升级；所有旧表旧列逐行对账、foreign_key_check、command.check及降级重升通过。旧pending卡明确要求重新核对，不能补指纹后擅自执行。

本轮没有运行正常业务库升级，也没有把合成脚本连接到业务库。旧5个无关工作区文件保留：ReviewWorkbench.vue、ocr-e2e.cjs、review-e2e.cjs、student-journeys-e2e.cjs、review-initial-filter.regression-1.test.js。

## 联合链路与检查

浏览器脚本`chemai-frontend/tests/content-tools-e2e.cjs`在content-tools-06标记合成库执行15项工具，包含两条完整链路：

1. 学生四个真实消息逐步推进→键盘触发总结→SSE正文/来源卡→刷新→原个人计划生成与确认启用→新对话读最新活动计划→删除原会话后摘要404。375px无水平溢出，工具卡中文显示，跨账号切换到Teacher后不保留学生页面。
2. 私有图片上传→Agent发起扫描→真实管线识别/提取→公式证据→试卷/学生分组→Agent批改卡→教师点击→原逐题核对按钮→Agent正式保存卡→教师点击→一份正式考试记录及诊断任务，卡片回执record_id与原批次一致。

页面错误errors=[]。截图`qa-artifacts/student/content-tools/student-summary-375.png`、`teacher-ocr-saved.png`已查看；result.json记录15工具及实际记录ID，browser日志在`qa-artifacts/content-tools-browser.log`。早期脚本的异步按钮等待、OCR步骤切换和回执排序假设已修正，未绕过教师核对或审批。

- 全量后端：721 passed、1 skipped，583.90秒；跳过为需显式配置/授权的真实模型测试。日志`qa-artifacts/content-tools-backend-full.log`。
- 收尾相关回归：`pytest tests/test_content_tools.py tests/test_content_ocr.py tests/test_content_migration.py tests/test_agent.py tests/test_parent.py tests/test_models.py -q -x --tb=short`，104 passed，72.56秒。包括最后的辅导自检、来源压缩、只读目录权限和缓存指纹修改；新增用例不冒充已进入之前全量收集。
- 前端Node检查71 passed；生产构建75模块通过。最后中文卡片/自检状态变更再次构建通过。
- 浏览器两条完整链路通过，15工具齐全、errors=[]；仅fixture。真实外部模型/OCR输出质量未验收，无外部请求授权扩用。
- OpenSpec严格校验、差异空白检查及全部33项任务状态在交付前核对；测试仅有现有Starlette/anyio弃用警告，无失败项。

详细参数、角色、状态/失败、部署备份及安全回滚见`chemai-backend/docs/agent-content-tools.md`。本变更不自动提交、推送或归档。
