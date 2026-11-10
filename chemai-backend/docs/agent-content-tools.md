# Agent 辅导、OCR、记忆与报告

核心代码位于 `app/agent/tools/content_registry.py`、`content_contracts.py`、`content_access.py`、`tutoring.py`、`ocr_tools.py`、`memory_reports.py`。本轮按已修订提案提供15项合同：原13项撤回聊天写画像的update_student_profile，加入29号文档两项只读memory工具，以及已确认增加的正式保存入口。chemistry_tutor/simulate_experiment升级原学生兼容名称，原六专项策略别名继续兼容；不新增知识条目、浏览器/文件工具或分子图片。

## 角色、输入和输出

`GET /api/agent/tools?persona=Teacher|Tutor|Parent` 返回相应严格JSON Schema；Teacher账号可选Teacher/Tutor，Parent不能提升persona，Student走原学生ReAct入口。当前目录数Teacher27、Tutor14、Parent4、Student19，包含原有工具及旧专项别名，不是15项都向每个角色开放。

| 工具 | persona / 每运行上限 | 输入 | 主要返回 |
|---|---|---|---|
| chemistry_tutor | Student/Tutor/Teacher / 3 | query、可选problem/student_input/level/learning_context；教师变体可选target_student_id | text、mode、next_question、waiting_for_student、canonical_text、来源引用 |
| simulate_experiment | Student/Tutor / 2 | experiment_name或兼容query、可选conditions | 目的/仪器/步骤/现象/方程式/原理/安全/考点、teaching_simulation；条件不足返回clarification |
| balance_equation | Teacher/Tutor / 3 | equation≤500字符 | 最小正整数coefficients、balanced_equation、两侧atom_counts、audit、coverage |
| explain_concept | Student/Tutor/Teacher / 5 | concept、可选question/level/learning_context | explanation≤500字符、最多2个examples、check_question |
| draw_molecule | Student/Tutor/Teacher / 3 | name/formula至少一个，可选structure | representation=text、description、ambiguities、needs_review |
| step_by_step_solve | Student / 5 | problem/equation/query/learning_context；续步用tutoring_id、expected_revision、student_input，subject可选 | ID/版本、step/title/feedback/next_question、waiting_for_student、completed、informal |
| scan_answer_sheet | Teacher / 3 | batch_id、operation=status默认/start；start需expected_revision | batch_state/batch_status、任务/计数、准备页数、原页面入口 |
| grade_handwriting | Teacher / 2 | batch_id、operation=status默认/prepare；prepare需expected_revision、明确sheets | 建议/核对计数，或待教师确认的OCRAction |
| extract_formula | Teacher / 3 | page_id、expected_revision、offset/limit | 公式原文/可用LaTeX、片段、来源/位置/置信度、needs_review、分页 |
| save_grading_results | Teacher / 2 | batch_id、expected_revision、明确sheets（原PublishItem） | 保存确认卡、冻结范围，当前尚未正式写入 |
| summarize_session | Student/Tutor/Teacher / 2 | source_kind=student_conversation/tool_run、source_id；可选教师目标ID | summary_id/revision、summary≤200字符、topics/unresolved、source_range/truncated |
| memory_student_get | 全部persona / 1 | memory_type=all/diagnoses/learning_plan；Student固定本人，其他单生Target | 最多5条有效有权诊断、active_plan、正式profile/范围/basis、缓存状态 |
| memory_teacher_get | Teacher / 1 | teacher_id可选且必须本人 | 已保存教学风格/难度/班级配置；无配置configured=false |
| generate_parent_report | Teacher / 5 | 单生Target、week_start可选 | preview_id、事实/范围/指纹、summary≤200、detail≤1200、最多3建议、preview_only=true、sent=false |
| weekly_digest | Student/Teacher/Parent / 2 | week_start可选；Student固定本人，其他单生Target | 正式周期事实、summary≤400、最多3建议、范围、预览标记 |

Target沿用诊断组的学生/班级ID或名称解析；班级只辅助单生定位，多命中返回候选，不能取第一人。分页默认20、最大100。level为junior/senior/default，只影响语言。严格拒绝teacher_id等身份注入（教师偏好读取只作本人一致性核对）、role、approve、任意画像JSON和未知字段。

Teacher/Tutor/Parent沿用 `{status,tool,data,error}`；Student沿用 `{status,title,guidance,result}` 和8192字节限额。state表达领域状态；preparing映射in_progress，pending映射pending_approval，证据不足、需选择、真实失败分别报告。单工具限次不放宽原学生整轮最多4次执行/Provider预算。

## 教学行为与调用示例

Teacher请求先 `POST /api/agent/tool-runs`，body `{}`或`{"persona":"Tutor"}`。随后调用 `/api/agent/tool-runs/{run_id}/calls`：

```json
{"call_id":"client-unique-id","tool":"balance_equation","arguments":{"equation":"H2+O2->H2O"}}
```

成功data包含 `coefficients:[2,1,2]`、两侧H=4/O=2及原四维规则审核。精确算法只覆盖支持完整解析的中性分子式，最多20种物质/20类元素，最小系数≤10000；无正解、多自由解、离子/复杂结构和不完整输入如实需核对。元素守恒不代表条件/产物/空间结构审核通过，原warning保持。

学生分步辅导示意：

```json
{"problem":"已知质量，如何求物质的量？","subject":"stoichiometry"}
```

下一轮真实学生回答后，模型可调用：

```json
{"tutoring_id":"server-uuid","expected_revision":1,"student_input":"先核对质量与单位"}
```

状态绑定本人对话、真实user消息与题目指纹。一个真实新回合最多推进一步，错误停留，同消息不重复推进；换题/旧版本冲突。第四步为学生自检，确认自检后completed=true，仅表示本轮辅导结束，不记成绩或正式掌握。六专题使用同一工厂：离子拆分、计量、氧化还原、平衡、周期律、有机推断，另有通用四步。

Teacher通用辅导≤800字符教研，Student/Tutor≤500字符启发。未开放答案的当前题不提供完整答案，先问学生已有思路。生成型工具的canonical_text通过原text_delta形成一份assistant正文，卡片只显示中文步骤/来源等元数据，避免再调用最终模型复述。普通检索仍走原综合回复；重连保持持久事件序号，不输出内部Thought。

实验是文字教学模拟，不是真实仪器操作/测量。条件不足通过clarification请求补充。分子工具只描述连接和官能团；仅C2H6O需区分异构体，未经专业结构计算的文字明确待核对。

## OCR 确认和正式保存

材料仍从原 `POST /api/ocr/batches` multipart上传，支持格式/大小及私有路径规则保持；工具只接受本人批次/页/作答ID，不接收任意路径或外网图片URL。状态读取不启动付费任务，页面轮询走原REST读取接口。

```json
{"tool":"scan_answer_sheet","call_id":"scan-1","arguments":{"batch_id":12,"operation":"start","expected_revision":3}}
```

OCR原管线为页面准备→文档解析/OCR兜底→提取→教师核对分组→建议批改→逐题复核→发布。结果区分任务pending/running/succeeded/failed/cancelled与批次业务状态，不能把识别完成称为成绩保存。extract_formula投影实际页文本/证据，带电荷原文不被静默改写，坐标/置信度没有就返回null；人工改文后不冒充旧供应商证据。

```json
{"tool":"grade_handwriting","call_id":"grade-1","arguments":{"batch_id":12,"operation":"prepare","expected_revision":5,"sheets":[{"sheet_id":31,"revision":2}]}}
```

grade.prepare仅生成OCRAction卡；教师在原OCR助手点击“核对范围，确认执行”，才通过 `/api/ocr/agent/actions/{id}/confirm` 派发任务。返回建议仍须逐题确认，模型不能设置final_score/confirmed。取消走同路径 `/cancel`。

逐题核对后：

```json
{"tool":"save_grading_results","call_id":"save-1","arguments":{"batch_id":12,"expected_revision":8,"sheets":[{"sheet_id":31,"revision":4,"mode":"new"}]}}
```

再次返回需教师点击的正式保存卡。修订用mode=revise及record_id/record_fingerprint/reason，考试时间按原规则核对；没有明确目标不能静默选择一次旧考试。确认卡15分钟，指纹包含作答/试卷/目标正式记录，确认重查当前账号、任教与版本。旧迁移前pending卡要求重建，已完成回执保留。

共享OCRAction有租约/CAS领取，动作ID是业务幂等键。保存按原逐学生事务返回成功/失败明细；不宣称全批原子成功。首份已提交后进程中断，显式恢复会识别原Publication和自有批次修订，再检查未完成项，避免重复考试尝试。外部改分/材料变化仍409。正式保存触发的是诊断任务，不能宣称已诊断完成。

## 文档记忆与独立摘要

不提供update_student_profile、辅导画像表、写画像API或“保存为画像”按钮。每次请求读取正式姓名、障碍分布、练习完成数等；新旧三维/四类分别带schema，成绩/诊断/掌握度仍由原业务维护。

memory_student_get先按对象授权过滤，再读最多5条有权有效诊断与当前active计划；draft/archived不当当前。Teacher/Tutor限当前化学任教和本人负责来源，Parent限当前绑定孩子/epoch，Student固定本人。长期AsyncSqliteStore只缓存真实业务安全投影，按实际actor/目标/角色/绑定隔离，命中仍以正式basis/版本为准；写入失败best-effort，以数据库安全投影回退，不阻塞辅导，不从聊天生成偏好或画像。

教师偏好工具只读已保存白名单：`('school',school_id,'teacher',teacher_id)` namespace下preferences；本轮不提供新编辑器。没有保存数据返回configured=false，不能把模型猜测当作已有配置；班级配置仅本人当前班级/合法难度字段，不输出密钥或其他字段。

summarize_session只总结本人当前成功会话或本人已完成的辅导工具观察，最多最近20条、每条120字符、摘要≤200字符，返回真实来源和是否节选。教师任教不等于可读学生私聊。摘要作为对话内容回读，绝不进入学生长期诊断记忆；删源后不可回读，不删除正式诊断/计划。

学生“总结本次辅导”通过原消息接口的可选 `tool_intent:"summarize_session"` 精确派发，保留原运行、预算和SSE。新字段为空时保持旧请求指纹兼容；其他意图拒绝。只读详情：`/api/agent/session-summaries/{id}`、`/api/agent/tutoring-states/{id}`，均重查本人和来源，不新增生成捷径。

## 报告、周界与失败

generate_parent_report为Teacher负责范围内的单生家长可读预览；weekly_digest为各角色单生安全正式周事实摘要。默认上一完整北京时间周，周一00:00至下周一00:00右开，显式week_start须已结束周的周一。pending不计正式完成，满分正确率与部分得分率分开，不捏造学习时长、排名、进步或无记录结论。

报告复用安全事实与共享数字校验，不调用原家长报告enqueue/process_one发布器。结果preview_only=true、sent=false，不更新WeeklyReport.head_revision或站内通知。模型不可用保留facts并ai_state=unavailable；等待期间改分/撤权则要求重生成或拒绝。有效预览可从 `/api/agent/content-previews/{id}` 回读，同依据生成复用持久结果；未知外部结果不自动重新付费。

## 迁移与验收

新增兼容迁移0014：三张派生内容表和OCRAction租约字段；不修改既有迁移，不新增依赖，不创建学生画像表。正常业务库本轮未升级。部署应先停服务/worker，做SQLite主库/WAL/私有资源/Agent存储一致性备份，再显式 `alembic upgrade head`、检查current/外键与工具角色。存在新内容/动作时拒绝有损downgrade，回滚停服恢复完整备份与匹配代码；不得删除正式OCR记录绕过保护。

全程使用隔离库验证。合成演示从后端目录启动（必须新文件名）：

```powershell
.venv/Scripts/python.exe scripts/content_demo.py --database ../qa-artifacts/student/content-tools-local.db --port 18766
```

根目录运行：

```powershell
. .\.tools\env.ps1
node chemai-frontend/tests/content-tools-e2e.cjs
```

脚本拒绝真实供应商模式，只使用标记的合成库与模型/OCR替身；浏览器执行真实SSE、教师逐题核对及审批保存。真实外部模型/OCR质量和费用边界本轮未验收，旧一次性学生demo授权不扩大。完整规格、计数对账和检查结果见 `openspec/changes/add-agent-tutoring-ocr-memory-tools/verification.md`。
