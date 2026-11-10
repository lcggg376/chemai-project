## Context

动机与范围见proposal.md。本次以29号§3.3中用户列出的七工具及§4–5角色/Guard为依据，参考39号固定组件协议。文档该节实际还含通用辅导、家长报告生成和发送，本次不加入。用户已确认“推送为待启用计划，学生确认后启用”。

当前基线：
- `app/agent/tools/teacher.py`仅有出题题库七项，启动断言固定七名称且角色都为Teacher/Tutor；`common.Context`只接受教师，不能只加Parent元数据后放行。
- `diagnosis_api.class_reports`、`services.diagnosis.report_for/valid_result`已有有权诊断与陈旧判断。旧`BarrierProfile`为concept/reading/expression，正式`DiagnosisProfile`为concept/calculation/reading/forgetting，不能假定两者能直接转换。
- `practice_api`已有预览/发布，但Assignment请求最多五人；`adaptive_practice.parameters/zpd`包含正式证据、冷启动、薄弱点和障碍矩阵，题目在学生开始时按原算法生成/审核。
- `StudentPlan`归属学生account，run_id目前非空并指向StudentRun；个人计划生成/启用和来源执行已存在。`plan_info`硬编码个人来源并直接读取run.error，不能把教师run伪装成StudentRun。
- `learning_notifications.emit`及Delivery/Notification已有持久站内投递；StudentPlans和NotificationCenter已上线，但学生消息目前只有复习导航分支，尚无教师计划接收/定位。
- 主规格仅同步出题工作台和化学审核，其他已完成变更的规格作为兼容输入；配置文件“前端未实现”是历史描述，实际代码为准。Git已有无关复习页/E2E改动，实施应保留。

## Goals / Non-Goals

**Goals:**
- 在现有工具层内增加七项可调用合同及角色安全投影，Teacher合计可见原七项和新七项，Tutor保持原题库七项，Parent仅新组中两项。
- 使用一个业务事实源完成“诊断→ZPD预览→审批布置”及“计划草稿→发送待启用→学生确认→真实任务”的闭环。
- 使批量范围、草稿版本、实际业务回执和消息投递状态在重试/权限变化后可核对。

**Non-Goals:**
- 不建设完整教师ReAct聊天/SSE/多Agent平台，不改现有学生和家长聊天引擎的选择机制；新工具可由JWT工具适配器和后续编排器调用。
- 不重写错因分类、ZPD、批改、复习间隔或正式画像，不自动触发诊断重算；不把教师计划直接写入旧current_plan。
- 不新增家长报告发送、外部消息渠道、批量逐生周报、独立知识条目或跨角色写权限。

## Decisions

### D1. 按工具组扩展目录，复用执行机制并隔离角色上下文

新增`app/agent/tools/student_management.py`、严格contracts及诊断/分配/计划适配模块。把原“必须恰好七项、角色相同”的断言改为各组声明与处理器双向校验，保留原七项合同。公共执行机制仍使用ToolRun稳定call_id、规范参数指纹、持久计数、重复别名、期限和脱敏审计；不能复制一套不受限的旁路dispatcher。

教师原`/api/agent/tools`、`/tool-runs`、`/calls`扩展为经实际JWT角色过滤的工具入口，原Teacher/Tutor请求兼容。角色配置仍与元数据取交集。Parent有独立受限上下文，不能经过teacher-only identity后简单跳过学校检查；教师工具仍复用严格教师guard。Parent运行限定一个当前绑定孩子，首次解析唯一孩子后冻结student_id/binding_id/access_epoch；换孩子须另开运行，无唯一目标先返回候选。Parent请求Teacher/Tutor persona不能提升权限，Student不能进入此工具门面。

保留当前15分钟运行/审批窗口、12次新运行/分钟、单次活动120秒/Provider预算和64个调用标识上限。读取缓存/历史、模型前后及写事务前重验当前身份；家长绑定撤销/重绑epoch变化后不重放旧孩子结果。原学生REGISTRY与家长只读聊天不会因目录扩展自动获得教师工具。

替代方案：把新工具一概标为Teacher/Tutor不符合29号；把所有上下文都改成弱化的“已登录即可”会破坏原题库权限。采用公共机制和角色专属guard。

### D2. 七项输入与返回合同

共同定位字段：`student_id`正整数或`student_name`（1–100字符）；`class_id`或`class_name`（1–100字符）。同类同时给ID/名称须一致，学生+班级时班级为范围约束。正整数严格拒绝bool，额外字段拒绝。列表默认offset=0/limit=20，上限100；分页读取走相同授权的只读详情入口，不额外消耗模型调用次数。

| 工具 | 角色/限次 | 输入 | 成功data及行为 |
|---|---|---|---|
| diagnose_barrier | Teacher、Parent / 2 | 学生或班级定位至少一个；可选paper_id、分页 | mode、student/class、profile_schema、分布/主导类型、weak_points、coverage、basis、状态；Parent仅单生安全聚合 |
| show_diagnosis | Teacher / 1 | 学生/班级定位；可选paper_id | component=diagnosis_panel、scope、summary、report_state、站内path/params；不创建诊断任务 |
| show_students | Teacher / 1 | 可选班级定位、query、profile_schema、barrier_filter、分页 | mode=classes/students/filtered、items、class_total/filtered_total、next_offset、component；无班级无过滤返回班级列表 |
| weekly_report | Teacher、Parent / 2 | 学生定位；可选班级辅助定位、week_start | student、period/as_of、facts/sample_count、text≤200字符、sources、basis_hash、status；仅班级时返回学生候选 |
| assign_adaptive_practice | Teacher / 1 | 班级或student_ids；可同时提供班级与子集作约束；knowledge_points(1–20)、question_count(1–20默认10)、question_types(四型子集默认choice) | preview_id/state、完整recipient_count、逐生参数分页入口、basis、action_id/expiry；仅审批后返回assignment_id/recipient_ids/发布回执 |
| generate_learning_plan | Teacher / 5 | 单生定位；可选目标knowledge_points(最多20) | plan_draft_id/revision、student、plan_text、plan_data、basis_hash/as_of、component=learning_plan、limitations；不发送 |
| send_learning_plan | Teacher / 2 | student_id、plan_draft_id、expected_revision | plan_id/delivery_id/source_revision、state=draft、activation_required=true、notification_state、path；执行明确发送，不另增通用审批门 |

统一沿用`{status,tool,data,error}`及原status枚举；missing_prerequisites/insufficient_evidence/preparing使用严格data.code/state，外层分别为invalid_arguments/not_found/in_progress，避免破坏旧消费者。无权404、角色403、登录失效401、版本/范围变化409；输出明确needs_selection/not_found/unavailable。前端合同只含固定组件、合法数据和站内路径，不返回可执行HTML或原始内部推理。

名称解析先查询有权集合，再执行精确/规范化/模糊匹配，绝不先在全库命中姓名再过滤。规范化覆盖“高一一班/高一(1)班/高一（一）班”，只有唯一候选才选择；仅ID但附带错误姓名/班级不能无声忽略。

### D3. 诊断事实投影与周报取数

从既有路由提取查询/DTO服务，而非在工具内调用带Depends路由。教师源范围沿用任教化学关系、managed_exams和本人负责的练习/复习/强化；不会用伪造的学生Principal读取全校或其他教师私有结果。诊断默认取该有权范围最新已完成、正式判分、依据有效的记录；指定paper_id则固定范围。班级每生取同一规则的最新报告，输出规则、各自as_of及覆盖数，不能把不同考试假装为同场成绩。

输出`profile_schema=legacy-three-v1/diagnosis-four-v1`；四类为默认正式结果，有旧三维时作为单独legacy_profile及来源。班级按schema分别统计；无记录、陈旧、待诊断和mixed各自计数。不得将已有全局Student画像直接包装为本教师本次班级统计。缺少有效报告返回insufficient_evidence/ready=false，不自动enqueue重新付费诊断。

Parent使用`parent_access.binding`和`parent_evidence`公开事实白名单，加受控障碍聚合字段；不返回`report_for(..., teacher=True)`、原题、答案、作答、内部override原因或同班数据。教师审计备注也不进入周报/计划提示词。

周报默认上一个完整北京时间自然周（周一00:00至下周一00:00，左闭右开），显式week_start必须为已结束周一。正式事实包含来源、样本、分数率、知识点和可得对比；pending不当错误。复用Provider输出≤200字符摘要并防止无依据推断；无模型保留结构化事实、text为空并标unavailable，不填示例文。工具只产生短周报观察，不自动触发已有家长完整周报的调度、版本发布或通知。

替代方案：直接重用家长全量数据给教师可能扩大跨教师范围；直接重用教师原始报告给家长会泄漏答案。采用角色投影共享事实计算。

### D4. 整班ZPD预览与原子发布

把练习preview/publish业务提取为可被既有REST和工具共同使用的服务，旧REST五人限制保持原合同，新内部整班入口能处理完整授权名册。`class_id + student_ids`解释为班内明确子集；只给class_id则冻结整班学生ID，不按首次分页或前五人截断。无班级且给ID集须逐一验证本人任教化学关系。

每生预览直接调用既有parameters：最近30道正式结果40%/70%边界、冷启动medium、概念障碍降一档、薄弱点Top3及题型策略；客户端/模型不得提交最终难度/正确率代替计算。预览显示base_zpd、adjusted difficulty、accuracy/sample_count、barrier/strategy、知识点/题型、依据版本和候选量。

持久预览头及逐生行，名单和结果按页读；小班可同步完成，超过50人使用有租约的可恢复只读预览任务分批计算，返回preview_id及preparing进度。审批只有完整预览完成后才可进行，不能批准半班。预览worker不调用生成模型、不创建题目/PracticeSession，可安全从未完成学生恢复；按授权证据批量取数，避免逐生反复扫描全库。

准备`ToolAction(kind=assign_adaptive_practice)`，指纹绑定教师、全体学生/班级名册、配置、逐生证据/参数版本。可信确认API复核当前身份、名册及依据，变化则409要求重新预览；取消/过期不发布。写入PracticeAssignment、完整PracticeRecipient、原发布审计和成功回执在一个短事务中；没有外部模型等待，不能循环调用五人路由造成多份发布或半班成功。

预览参数是带时间的预计值；发布回执不冒称已生成题目。学生实际开始时原算法依最新证据重新计算参数，仍使用既有AI优先、题库兜底、warning教师核对和主观题正式复核。此动态行为在预览和回执中说明，保留既有业务语义。

### D5. 计划草稿、发送与学生计划存储

新增教师计划草稿（owner teacher/account、student_id、content、revision、hash、basis_hash、basis/policy、created_at），不复用题目ToolDraft结构。生成使用经授权正式证据和现有PlanContent七日合同，关联题源须属于该学生及负责教师；复用计划来源校验，不能模型编造source_id。证据不足且无目标时先补充目标，有目标则标注limited_evidence；无有效任教关系拒绝。

发送接受草稿引用与版本，不接受任意plan_data、接收账号、origin/active或审核字段。send是独立明确提交工具，复用可信工具调用即可，不对29号未要求的计划发送另设审批；generate和只读面板不会自动串联发送。写前校验教师权限、学生活动账号、草稿学生/版本/内容hash、正式依据和来源。无活动学生账号返回明确不可送达，不创建账号或伪报成功。

扩展StudentPlan：origin_kind（原行回填personal）、created_by_teacher_id、source_draft_id/source_revision；教师来源允许run_id为空，原personal仍必须关联StudentRun。account_id始终为接收学生账号，不写教师账号或伪造学生run。以source_draft_id/source_revision/account_id唯一约束及发送回执保证跨run去重，修改版另成新待启用计划，不覆盖旧版本。计划、发送回执及通知事件同事务提交；工具调用观察可从业务回执恢复。

提取origin-aware plan_info、activation、start_task和source validation：个人计划仍用原本人basis规则；教师来源按教师授权证据指纹复核，不能将教师范围hash和学生全量report hash直接比较导致永远409。学生只能启用/执行/归档收到的计划，不能编辑教师草稿或改来源；陈旧依据要求教师更新，不由学生自动重生成冒充教师原文。

只在学生确认后把state由draft变active；替换沿用replace_current明确确认，保留旧计划、任务链接与正式进度。旧current_plan只读保持。StudentPlanLink和原正式完成规则复用；memory.profile查询实际active计划，不包含教师草稿或待启用计划。

替代方案：直接覆盖Student.current_plan无法使用现有确认/进度；另造一套学生计划表会分裂活动计划和任务恢复；伪造StudentRun则破坏身份与失败重试语义。选择带来源的现有StudentPlan扩展及专属教师草稿。

### D6. 站内推送、界面衔接与投递状态

在发送事务中调用既有通知emit，audience=students，逻辑键绑定接收计划及源版本；内容仅含教师公开来源、标题和本人计划目标。复用NotificationEvent/Delivery及后台投递，不新增外部消息服务。发送receipt含plan_saved=true及notification_state=queued/delivered，投递失败可恢复且不导致重新建计划。学生离线仍能在后续登录看到待启用计划；重复发送不得把已读消息标成一条新的未读。

更新通知授权/详情取数，使教师计划源关系失效时显示不可执行原因；通知的历史说明不授权继续任务。StudentPlans显示教师来源、待启用、依据和计划原文，保留现有个人计划生成入口；所有origin分支包括重试/启用/任务/家长只读均正确处理run_id为空。通知点击走现有`/student/report?view=plan&plan_id=...`，不能进入家长只读分支或错误跳转复习中心；刷新、Back、账号切换和错误状态保持正确。

教师诊断/名单工具仅输出固定组件合同及原`/diagnosis`、`/practice/manage`路径；本次不创建完整教师聊天页面或新的SSE渲染器。学生计划/通知改动遵守DESIGN.md、公式渲染和窄屏可访问性。原计划启用后的家长通知保持原授权规则，不将教师发送本身变成家长报告推送。

### D7. 迁移、限额与验收

预计0013新增教师计划草稿/发送回执、练习预览头/逐生行/可恢复任务及ToolRun范围上下文，扩展StudentPlan可空run_id和来源字段/唯一约束。通过数据库约束与服务校验保证personal/teacher两种来源合法；原数据只补兼容默认值，不改ID或复制旧计划。若实施前head已变化则追加下一版本而非改写已有迁移。

审批、计划和通知保持短写事务；模型/网络等待不持SQLite写锁。审计只记录账号/学生/班级/动作/状态/耗时与依据标识，不记录原始对话、答案、内部备注或密钥。大班响应返回数量及分页引用，不将全班明细堆入ToolRun.calls或模型上下文。

验收分别覆盖合同/角色、同名解析、新旧画像、正式证据/unknown、周界、ZPD边界/整班>5人、审批并发、计划源/版本、推送事务、通知故障恢复、学生启用/替换和既有题库/学生/家长回归。确定性模型与HTTP替身不能冒充真实供应商效果；真实模型仅在既有授权和合成数据条件下验证，无配置或无相关授权如实记录未验收。

## Risks / Trade-offs

- [旧三维与四类诊断不一致] → 独立schema/覆盖，使用有效记录与明确unknown，不建立猜测映射。
- [家长工具成为教师数据旁路] → Parent上下文绑定当前孩子及epoch，专属安全DTO，前后和回放都复核授权。
- [整班大于五人与预览耗时] → 内部共享发布服务、完整名册快照、持久分页预览及可恢复纯计算任务，审批原子发布。
- [生成后证据或任教关系变化] → 依据/源指纹和版本核对，变化拒绝旧动作/发送/启用并保留说明。
- [教师计划来源打破旧run依赖] → 来源约束、统一来源感知投影，回归全部个人计划、家长只读和重试分支。
- [计划已保存而消息未送达] → 原子事件与发送回执、可恢复投递、区分queued/delivered及只保存一次。
- [模型概括或计划不准确] → 有界正式事实、严格结构/来源校验、明确依据限制，发送与生成分离且不自动启用。

## Migration Plan

1. 实施前记录最新head（当前0012）、原未提交改动及业务模型/接口基线，追加兼容迁移。
2. 在新隔离库及含个人活动/历史计划、任务链接、旧画像、发布任务和站内消息的旧版本隔离库验证升级、数据ID/进度和外键/模式一致性；不自动升级正常业务库。
3. 部署前停应用/worker并备份业务SQLite、私有派生记忆及审计目录；安装匹配代码后显式升级，启用预览/投递worker并运行学生收件、待启用和任务恢复冒烟。
4. 回滚优先保留新增数据并用兼容代码停用新工具。已有教师来源计划后，不能把可空run_id数据直接交给旧代码或执行有损降级；如需还原，保全上线后数据并使用完整备份和匹配版本。
