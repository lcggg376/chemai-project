# Agent 诊断与学生管理工具

对应29号设计 §3.3 中指定的七项工具。入口沿用 JWT Gateway、持久工具运行、调用限次、规范参数去重和审计；核心代码在 `app/agent/tools/`。不新增化学知识条目、家长完整报告工具或教师聊天平台。

## 角色、参数和结果

`GET /api/agent/tools` 返回实际账号可用的 JSON Schema。Teacher 为题库七项加本组七项；Tutor 保留题库七项；Parent 本组仅两项；Student 使用原学生工具入口。persona 不能提升 JWT 账号权限。

| 工具 | 角色 / 每运行上限 | 输入 | 返回 data 主要字段 |
|---|---|---|---|
| diagnose_barrier | Teacher、Parent / 2 | Target，另可传 paper_id | mode、report 或 items、coverage、distributions、basis |
| show_diagnosis | Teacher / 1 | 同上 | 同诊断，另有 component=diagnosis_panel、path=/diagnosis、params |
| show_students | Teacher / 1 | Target、query、profile_schema、barrier_filter | mode=classes/students/filtered、items、class_total、filtered_total、分页、component=student_list |
| weekly_report | Teacher、Parent / 2 | Target、week_start（可选 YYYY-MM-DD） | student、period、facts、text、summary_status、basis_hash、component=weekly_report |
| assign_adaptive_practice | Teacher / 1 | Target 或 student_ids；knowledge_points；question_count=10；question_types=[choice] | preview_id、state、recipient_count、completed_count、students、config、action_id、detail_path |
| generate_learning_plan | Teacher / 5 | Target、knowledge_points（可选） | plan_draft_id、revision、student、teacher_name、plan_text、plan_data、basis、basis_hash、content_hash、limitations |
| send_learning_plan | Teacher / 2 | student_id、plan_draft_id、expected_revision | plan_id、delivery_id、source_revision、state、activation_required、plan_saved、notification_state、path |

Target：student_id、student_name、class_id、class_name 均可选；同时提供 ID 和名称必须一致；班级约束学生范围。分页 offset 默认0、limit 默认20、最大100。未知字段（包括 teacher_id、approve、active）拒绝。学生/班级名称只在当前有权对象中匹配，多命中返回 needs_selection 和候选分页，不能取第一人。班级支持中文数字/括号规范化。

show_students 无筛选时列化学任教班级；指定班级列学生；按 query 或障碍过滤时返回同权限集合内名单。默认 profile_schema=diagnosis-four-v1，可显式指定 legacy-three-v1；expression 只属于旧三维，calculation/forgetting 只属于四类。

题目数1–20、知识点1–20项，题型 choice/fill_blank/calculation/experiment。明确 student_ids 时无五人上限；现有 REST 手动预览的五人限制保持。

每项调用外层使用既有 `{status, tool, data, error}`。data.state 描述领域状态；not_found/insufficient_evidence 不表示工具伪造一个正常结果；preparing 对应外层 in_progress，pending 对应 pending_approval，模型不可用返回 unavailable。列表含 total/offset/limit/next_offset。

## 调用示例

先 `POST /api/agent/tool-runs`，body `{}`（或合法 persona），取得 run_id。调用：

```json
{
  "call_id": "caller-unique-id",
  "tool": "diagnose_barrier",
  "arguments": {"class_id": 12, "offset": 0, "limit": 20}
}
```

提交到 `POST /api/agent/tool-runs/{run_id}/calls`。单生参数可用 `{"student_id":31}`；指定考试加 paper_id。所有示例 ID 都必须替换为当前账号有权的真实 ID。

练习示例：

```json
{"tool":"assign_adaptive_practice","call_id":"practice-1","arguments":{"class_id":12,"knowledge_points":["化学式"],"question_count":10,"question_types":["choice"]}}
```

返回示意（省略分页默认字段和逐生明细）：

```json
{"status":"pending_approval","tool":"assign_adaptive_practice","data":{"state":"pending","preview_id":"preview-uuid","recipient_count":40,"completed_count":40,"action_id":"action-uuid","notice":"仅发布后才建立任务；实际开始按最新正式证据计算ZPD并审核题目。"},"error":null}
```

仅受信任确认入口调用 `POST /api/agent/tool-actions/{action_id}/confirm`，body `{"approve":true}`；取消传 false。模型参数不能确认审批。返回 receipt 明确 questions_generated=false。

生成示例 arguments=`{"student_id":31,"knowledge_points":["化学式"]}`。随后可查看/编辑 `GET/PUT /api/agent/plan-drafts/{draft_id}`：

```json
{"expected_revision":1,"plan_data":{"title":"七日巩固","tasks":[{"day":1,"knowledge_point":"化学式","count":1,"mode":"adaptive","source_id":null}]}}
```

上例仅示意单项；真实 PlanContent 必须有第1–7天各一项、每日1–10题。mode 可为 adaptive、assignment、review、reinforcement；后三者必须引用本人、当前教师范围且知识点匹配的有效来源。保存会递增 revision。

明确要求推送后，再调用 send_learning_plan：

```json
{"student_id":31,"plan_draft_id":"draft-uuid","expected_revision":2}
```

返回 data 示意：

```json
{"state":"draft","plan_id":52,"delivery_id":"delivery-uuid","source_revision":2,"plan_saved":true,"activation_required":true,"notification_state":"queued","path":"/student/report?view=plan&plan_id=52"}
```

同一来源版本跨运行重试返回同一计划/回执，保留其后续 active/archived 状态；旧版本或错误学生409。生成草稿不会发送、建学生计划或布置作业。send 是独立提交工具，遵循教师明确发送意图，无新增审批门。

辅助只读接口：`POST /api/agent/student-query` 接受同 show_students 参数用于翻页；`GET /api/agent/practice-previews/{id}?offset=50&limit=50` 读取进度/分页；工具运行详情会重查当前授权，撤销后旧观察与练习动作不再展示。

## 诊断、周报和权限

教师范围为当前化学任教班级、本人管理考试和原教师范围正式练习证据。诊断复用现有 report_for 的只读结果，不触发付费重算或写画像。逐生选择最新有效已完成记录；没有有效结果时如实给 unknown/pending/stale/mixed 与覆盖统计。班级汇总并不保证所有学生来自同一场考试。

四类正式错因 concept/calculation/reading/forgetting 与旧 concept/reading/expression 分别带 diagnosis-four-v1、legacy-three-v1；不把表达映射成计算，也不把旧画像当作当前考试结论。待复核诊断不算确诊。

Parent 每个运行绑定一个当前孩子和 binding/access_epoch；多个孩子先选择，撤销/重绑后旧运行不能回读或切换孩子。模型只获得安全汇总，不含原题、学生答案、教师内部备注。

周报默认北京时间上一完整周，周一00:00至下周一00:00（右开）；显式 week_start 必须是已结束周的周一。教师与家长分别用现有有权证据投影，pending/未来记录不算正式事实。text 最大200字符；无记录不写成“没学习”，模型失败保留事实并如实标注 unavailable。不会自动发布家长版本周报或发通知。

## 整班预览、计划和恢复

练习预览冻结全班或显式子集，无五人截断。50人以内同步计算，超过50人保存 preparing，预览 worker 每批50人、租约120秒、可恢复。bulk evidence snapshot 避免对每个学生重复扫描全班证据/候选池。预览只计算参数和候选数量，不生成题目/会话，不调用付费模型；未完成没有 action_id。恢复依赖服务启用现有 practice_worker（默认启用）。

审批重查名册、身份版本和逐生依据；变化409要求重新预览。审批事务只创建一份 PracticeAssignment、全部 PracticeRecipients 和原审计/回执；重复确认幂等，取消/过期不发布。学生真正开始时继续原最近30题40%/70% ZPD、冷启动、障碍矩阵、题库兜底和题目审核流程，预览参数不是永久固定难度。

教师草稿独立存储；发送时在一个事务中写接收学生 account 的 StudentPlan、逻辑 NotificationEvent、发送回执。来源 origin_kind=teacher，run_id=NULL，记录 teacher/draft/revision；个人来源仍绑定原 StudentRun。通知 worker 只给指定学生投递，queued 不宣称已送达/已读，故障后恢复同一逻辑消息。

学生详情显示教师来源和“待你启用”。启用时校验教师范围 basis，而个人计划保持原全量 basis；取消替换保留原活动计划，确认才归档旧计划。待启用计划不进入 active 记忆。活动计划任务复用原练习/作业/复习/强化来源校验和正式进度，打开页面或未复核结果都不算完成。任教关系失效后标明不可执行。

## 迁移、部署和验收

新增 Alembic 0013，不修改既有迁移，不新增依赖。本轮仅升级隔离测试库，正常业务库未升级。部署时先停服务和 worker，对实际 SQLite 主库及 WAL/SHM、私有资源和 Agent 存储做一致性备份，再在后端虚拟环境执行 `alembic upgrade head`；启动后检查 `alembic current` 为0013、外键检查、工具注册及 worker。不能以启动演示脚本升级业务库。

未产生教师 StudentPlan 时支持 downgrade 0012；已有教师计划时降级明确拒绝，不能丢弃计划伪装成功。回滚应停服务后恢复完整0012备份及匹配代码；不得删除教师计划来绕过保护。含旧活动计划、任务链接、个人运行和通知的迁移测试逐表对账，并验证 downgrade/re-upgrade 与模式一致。

隔离演示（从后端目录，使用新文件名）：

```powershell
.venv/Scripts/python.exe scripts/management_demo.py --database ../qa-artifacts/student/management-tools-local.db --port 18764
```

从根目录另开终端：

```powershell
. .\.tools\env.ps1
node chemai-frontend/tests/management-tools-e2e.cjs
```

仅使用明确标记的合成库、确定性模型及真实站内投递/审核链路；脚本拒绝真实供应商模式。浏览器覆盖七工具、审批、改稿、通知、待启用、替换、刷新/历史、窄屏/键盘、账号切换及真实任务正式进度。本次未做真实外部模型验收；相关配置和授权需单独核对。逐场景证据见 OpenSpec 变更中的 verification.md。
