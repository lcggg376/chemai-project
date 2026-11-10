# Diagnosis & Students 七工具验收

日期：2026-11-10。基线：本地 master，既有学生 Agent 与题库工具提交为399431c、cae4573；迁移从0012扩展到0013。29号文档实际 §3.3 为10项，本变更只实现用户指定七项；不含 chemistry_tutor、generate_parent_report、send_report_to_parent，不建设教师聊天/SSE平台。

## 实现映射

| 工具 | 合同/领域实现 | 复用服务与主要场景 |
|---|---|---|
| diagnose_barrier | management_contracts.Diagnose、diagnostics | agent_learning.diagnosis → diagnosis.report_for；单生/整班、指定考试、安全只读 |
| show_diagnosis | DiagnosisPanel、diagnostics | 同一只读查询，固定 diagnosis_panel 与 /diagnosis 参数 |
| show_students | Students/StudentsResult、diagnostics | management_access 当前化学任教集合；班级/学生/过滤三模式及分页 |
| weekly_report | Weekly/WeeklyResult、diagnostics | agent_learning.weekly_facts、parent_evidence、Agent Provider；正式周期事实和短摘要 |
| assign_adaptive_practice | Assign/AssignmentResult、practice_tools | practice_assignments、原 adaptive_practice.parameters/candidates；完整名册、租约、ToolAction、原子发布 |
| generate_learning_plan | GeneratePlan/PlanResult、plan_tools | learning_plans.teacher_basis/sources_for/validate_content；现有 PlanContent、Provider |
| send_learning_plan | SendPlan/SendResult、plan_tools | StudentPlan、PlanDelivery、learning_notifications；学生待启用与幂等送达 |

公共入口为 agent/api.py，student_management 分组注册并由 teacher.py 校验，复用原工具运行去重/额度/持久观察。management_access 管当前对象权限和 Parent 单孩子 epoch；旧观察、动作和草稿回读也重查。管理存储集中 management_models.py，0013追加扩展；前端只修改 StudentPlans.vue 和 NotificationCenter.vue 接收链路。

## 逐规格场景映射

下表函数位于 `chemai-backend/tests/test_management_tools.py`（省略 test_ 前缀），其他文件明确注明。浏览器为 `chemai-frontend/tests/management-tools-e2e.cjs`。

| 规格要求 / 场景 | 证据 |
|---|---|
| 七工具注册 / 注册及伪造角色 | registry_contracts_and_roles；Teacher14/Tutor7/Parent2/Student拒绝，额外身份和approve拒绝；原题库合同回归 |
| 当前对象授权 / 同名学生和班级别名 | name_normalization_candidates_id_conflict_and_students_modes；同名候选、中文括号/数字、ID冲突、越校404 |
| 当前对象授权 / 中途撤销范围 | parent_child_binding_replay_revoke_and_hidden_fields、concurrent_plan_send_replace_cancel_stale_basis_and_permissions、empty_class_exam_scope_and_revoked_assignment_history；旧调用/历史/动作也撤销 |
| 双模式诊断 / 个体有证据 | formal_diagnosis_preserves_schemas_and_parent_whitelist；真实正式诊断服务处理合成计算证据 |
| 双模式诊断 / 班级混合和无数据 | diagnosis_two_modes_unknown_legacy_and_no_mutations；覆盖/分布/unknown，不创建 DiagnosisJob；正式用例另验证 stale |
| 画像维度 / 新旧画像共存 | formal_diagnosis_preserves_schemas_and_parent_whitelist；calculation 与 legacy expression 分离，Parent 白名单 |
| 展示面板 / 只打开报告 | diagnosis_two_modes_unknown_legacy_and_no_mutations、浏览器 show_diagnosis；固定路径组件和真实空态，无副作用 |
| 三模式名单 / 障碍过滤及多页 | name_normalization_candidates_id_conflict_and_students_modes；跨本人班级unknown过滤、limit2/next_offset |
| 短周报 / 家长多孩子和弱证据 | weekly_empty_period_no_model_and_teacher_parent_sources、parent_child_binding_replay_revoke_and_hidden_fields、weekly_real_formal_facts_and_200_char_model_boundary；上一完整周/200字符/无模型保留事实 |
| ZPD审批 / 同班不同水平 | whole_class_preview_approval_cancel_and_one_assignment；共享原parameters；test_practice.py 的 test_zpd_boundaries 等覆盖40%/70%、冷启动、30题上限及原来源算法 |
| ZPD审批 / 全班审批和范围变化 | approval_detects_roster_changes_and_large_preview_resumes；53人分50+3恢复，半成品无action，名册变化409 |
| ZPD审批 / 发布与生成状态区分 | whole_class_preview_approval_cancel_and_one_assignment；无预览会话、9人一份任务9接收行，questions_generated=false；浏览器实际开始后走题目核对 |
| 持久幂等 / 确认后断线 | 同上双并发审批同assignment；原 test_question_bank_tools 的调用别名/重放/审批生命周期合同保持；计划跨run重试独立覆盖 |
| 计划生成 / 草稿不影响学生 | plan_generate_edit_send_receipt_and_student_pending_activation；发送前StudentPlan和NotificationEvent均0 |
| 计划生成 / 无诊断或来源失效 | plan_scope_version_sources_and_no_evidence_are_honest；缺目标、有限依据、错误来源、无活动学生账户均真实处理 |
| 草稿版本 / 修改或移用旧版本 | plan_generate_edit_send_receipt_and_student_pending_activation、plan_scope_version_sources_and_no_evidence_are_honest；编辑递增revision、旧版本409、目标/所有权检查 |
| 明确推送 / 重复发送或断线重试 | concurrent_plan_send_replace_cancel_stale_basis_and_permissions；并发/跨run同plan与receipt，不重置active状态 |
| 学生待启用 / 收到但未启用 | plan_generate_edit_send_receipt_and_student_pending_activation、浏览器；origin=teacher/run=NULL，draft状态，原活动个人计划保留 |
| 学生替换 / 启用取消与陈旧依据 | concurrent_plan_send_replace_cancel_stale_basis_and_permissions、浏览器键盘取消与确认；旧个人活动计划仅确认后归档、依据变化409 |
| 真实任务 / 恢复与失效 | teacher_plan_task_starts_once_and_tracks_real_confirmation；双击同会话、主观题待复核不计完成，正式教师改分后进度1；原 test_student.py 多来源计划任务回归；关系撤销拒绝 |
| 可靠通知 / 故障后恢复 | plan_notification_recovers_and_only_student_receives；提交后queued计划可见，独立worker恢复一条teacher_plan消息，重复发送不重复消息 |
| 可靠通知 / 错误接收者与关系撤销 | 同上他人plan404，concurrent_plan_send_replace_cancel_stale_basis_and_permissions；前端账号切换移除原学生计划 |
| 旧数据来源 / 升级前后并存 | test_management_migration.py populated0012对student_plans/links/runs/practice_sessions/learning_notifications旧列逐行对账、外键/模式检查、降级重升；test_student_migration.py 全历史兼容；浏览器原个人活动计划与教师计划并存 |

## 两条联合链路与业务对账

后端隔离fixture覆盖9人全班审批和53人大班恢复；审批前无Assignment/Session，双并发审批仅1份Assignment与完整Recipients，取消不增加数量。大班首批50、重建worker上下文后3人，最终53个Recipients。

浏览器在明确标记的management-tools-04合成库完成七工具调用：班级名单→整班诊断/单生面板→周报→整班预览→确认发布；随后生成→改稿revision2→推送draft→学生站内通知→计划定位→刷新/后退/前进→取消替换→确认启用→原个人计划归档→原任务开始→教师核对warning题目→提交单选→正式任务confirmed_count=1。

浏览器额外检查375px无水平溢出、键盘Enter可唤起并取消替换、1280px展示、切换教师账号后不保留学生计划；pageerror为空。Back按现有学生消息行为回列表，Forward重新定位计划。初版验收脚本曾遗漏原题目审核环节，已补齐真实教师审核请求，未绕过应用审核逻辑。

证据文件（Git忽略目录）：

- `qa-artifacts/student/management-tools/result.json`：七工具真实HTTP观察和计划ID。
- `student-pending-375.png`、`student-active-desktop.png`：学生待启用/活动状态截图。
- `browser-tests.log`：完整链路通过，7工具、errors=[]。
- `targeted-tests.log`、`backend-tests.log`：隔离自动化检查记录。

## 检查结果与边界

- 全量后端：`pytest -q --tb=short`，697 passed、1 skipped，419.78秒。跳过的是需显式启用/配置的真实模型验收。最后新增的空班考试权限/撤销后动作历史用例在下述专项重跑中覆盖，不冒充已包含于本次全量收集。
- 新工具与带数据迁移：`pytest tests/test_management_tools.py tests/test_management_migration.py -q -x --tb=short`，16 passed，22.02秒；包含收尾权限检查修改。
- 旧迁移与模型：27 passed；新旧题库/管理工具、学生计划与练习回归亦包含于全量结果。
- 前端：71项Node检查通过，75模块生产构建通过；构建/Playwright需要受控本地进程启动权限，获准后执行成功。
- 浏览器：七工具和两条完整链路通过，errors=[]；截图已人工检查。仅fixture、无外部模型。
- `openspec validate add-agent-diagnosis-student-tools --strict` 通过，`git diff --check` 无空白错误。

模型使用可控transport或确定性fixture；测试没有真实外部Provider费用/输出验证，没有发邮件/微信，没有正常业务数据外传。不同Provider真实输出质量不作为本轮已验收结论。

正常业务库未升级；仅测试临时目录及`qa-artifacts/student/`标记库应用0013。未修改旧迁移，无新增依赖。已有 ReviewWorkbench.vue、ocr-e2e.cjs、review-e2e.cjs、student-journeys-e2e.cjs 和 review-initial-filter.regression-1.test.js 的用户未提交改动保留。未提交、推送或归档本变更。

部署、备份、迁移/安全回滚和完整参数返回示例见 `chemai-backend/docs/agent-diagnosis-student-tools.md`。
