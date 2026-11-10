## Context

动机见proposal.md。用户最新要求记忆/画像部分按29号文档执行：撤回原清单中的update_student_profile，保留其余12项，加入文档的memory_student_get/memory_teacher_get及已确认的save_grading_results，共15项对外合同。chemistry_tutor和simulate_experiment已有学生兼容名称，不能重复注册为互相竞争的实现。此处修订只涉及记忆/画像设计，不改变其他已确认范围。

当前基线为9c6b563、Alembic0013。学生 Agent 在 `app/agent/runtime.py` 中使用持久 StudentRun/StudentToolInvocation、最多4次工具执行及原SSE，学生注册表导出兼容接口。教师工具使用独立分组注册表/ToolRun，目前14项；Parent只使用两项安全管理工具。身份由JWT决定，Tutor是教师账号可选persona，不能提升实际数据权限。

已有可复用链路：

- `agent/tools/student.py` 的 chemistry_tutor/simulate_experiment 目前主要返回辅导策略，再由最终模型输出；`context.resolve` 控制本人题目与答案可见性。
- `app/audit.py` 能保守解析常见中性分子式、检查元素守恒及四维规则；不能证明离子电荷、结构、条件或产物语义正确。
- OCR已有上传/私有预览、MinerU→百度兜底、真实原文/OCREvidence、结构化提取、逐题建议/复核、逐份原子发布、修订审计和诊断联动。`ocr_agent.py` 已有批改/保存确认卡与持久OCRAction。
- `agent/memory.py` 每次重算正式证据，再向AsyncSqliteStore的原命名空间best-effort缓存；不保存私有聊天正文。当前学生上下文只加载最近20条成功消息，不能声称已实现29号的无限历史摘要。
- `parent_reports.process_one` 会更新发布版本并emit通知，不能直接用于“只生成报告预览”；`parent_evidence` 与 `agent_learning` 已有安全事实查询。
- 工作区已有5个无关前端修复/测试改动，本轮规划和后续实施均须保留。

## Goals / Non-Goals

**Goals:**

- 将内容生成与正式评分/诊断分开，以同一业务服务适配学生和教师的不同工具信封。
- 提供有版本的单步教学状态、有来源但不写画像的会话摘要、文档定义的正式记忆读取及可靠的OCR审批恢复。
- 对所有生成与副作用建立调用标识、范围指纹、预算、失败和重放合同，跨账号/绑定变化重查。
- 接入已有学生聊天/工具卡与教师OCR卡片，验证实际用户链路。

**Non-Goals:**

- 不实现五个browse_*工具、文件/命令执行、六个额外专项辅导公开工具名、独立知识条目、分子图像或三维结构渲染。
- 不提供update_student_profile、聊天写画像、独立辅导画像表或“保存为画像”入口；不将教师任教关系扩展为读取学生私有聊天的权限。
- 不新增send_report_to_parent，不改变现有家长自动周报/通知调度，不建设完整教师聊天平台。
- 不把29号旧三维画像映射成当前四类诊断；不将记忆中的推测写入正式证据。

## Decisions

### 1. 以清单为公开合同，内部复用文档机制

| 用户工具 | 29号对应或差异 | 本期取法 |
|---|---|---|
| chemistry_tutor | §3.3通用辅导 | 升级原兼容适配器，服务端分Teacher/Student/Tutor |
| simulate_experiment | §3.5实验模拟 | 完整结构化教学模拟文字 |
| balance_equation | §3.5配平 | 常见分子式精确配平+保守四维审核 |
| explain_concept / draw_molecule | 原文无同名工具 | 按用户清单新增，通俗解释/结构文字 |
| step_by_step_solve | §3.4六专项及§22工厂 | 一个公开工具、内部六专题+通用四步模板 |
| scan_answer_sheet | §3.6识别进度及现有OCR管线 | 查询/发起识别，不新增上传系统 |
| grade_handwriting | §3.6批改答题卡 | 查询建议/创建批改确认卡，原流水线执行 |
| extract_formula | 原OCR公式识别能力 | 只投影当前页真实识别证据 |
| summarize_session | 原清单的会话摘要功能，参考§8–§9成本约束 | 只保存有来源摘要内容，不更新画像或长期学生记忆 |
| update_student_profile（撤回） | 原文没有此工具，用户要求按文档 | 不注册、不建辅导画像表 |
| memory_student_get / memory_teacher_get | §3.7、§9.1/§9.5 | 读取正式学生诊断/活动计划和教师已保存偏好 |
| generate_parent_report | §3.3家长报告 | Teacher生成预览，绝不调用自动发布器 |
| weekly_digest | 原文无同名工具，已有weekly_report | 新结构化周摘要，保留原200字周报 |
| save_grading_results | 用户补充确认、§3.6正式保存 | 保留正式保存入口，只创建教师保存确认卡 |

选择内部模板而非另加六个专项名称，保持辅导范围；按用户最新决定撤回此前“摘要更新非正式画像”的扩展，记忆只读文档所列真实业务数据和已保存配置。

### 2. 统一业务结果，保留两种旧信封

新增拟定模块 `app/agent/tools/content_contracts.py`、`tutoring.py`、`ocr_tools.py`、`memory_reports.py`，在学生/教师注册表各增加轻适配器；不让学生导入教师管理执行器，不伪造学生Principal，不从业务服务调用HTTP路由。共享生成/验证服务可放 `app/services/agent_content.py` 与 `agent_memory_reports.py`，实际文件划分允许在保持界面的前提下调整。

Teacher/Tutor/Parent仍使用原 `{status,tool,data,error}`；Student保留 `{status,title,guidance,result}` 和8192字节上限。业务data使用明确state、source、basis_hash、warnings及固定component合同，枚举兼容扩展不移除旧值；分页和详情只返回授权范围内的完整计数。未知字段拒绝。

| 工具 | 角色 / 每运行新执行上限 | 严格输入（除标记可选外必须提供） | 主要返回 |
|---|---|---|---|
| chemistry_tutor | Student/Tutor/Teacher，3 | query；可选problem、student_input、level、learning_context；教师变体可选target_student_id | text、mode、next_question、waiting_for_student、source |
| simulate_experiment | Student/Tutor，2 | experiment_name；可选query、conditions | purpose/apparatus/steps/observations/equations/principle/safety/key_points、teaching_simulation |
| balance_equation | Teacher/Tutor，3 | equation（≤500字符） | coefficients、balanced_equation、atom_counts、audit、coverage |
| explain_concept | Student/Tutor/Teacher，5 | concept；可选question、level、learning_context | explanation、examples（≤2）、check_question、warnings |
| draw_molecule | Student/Tutor/Teacher，3 | name或formula至少一个；可选结构说明 | representation=text、name/formula、description、ambiguities、needs_review |
| step_by_step_solve | Student，5 | problem/equation/learning_context至少一个；可选subject、student_input、tutoring_id、expected_revision | tutoring_id、revision、subject、step、title、feedback、next_question、waiting_for_student |
| scan_answer_sheet | Teacher，3 | batch_id；operation=status默认/start；start需expected_revision | batch、jobs、counts、pages_ready、state、detail_path |
| grade_handwriting | Teacher，2 | batch_id；operation=status默认/prepare；prepare需expected_revision及sheets[{sheet_id,revision}] | suggestion_summary、job_ids或action、review_required |
| extract_formula | Teacher，3 | page_id、expected_revision；offset/limit | formulas[{original,latex,snippet,source,needs_review}]、识别状态、分页 |
| save_grading_results | Teacher，2 | batch_id、expected_revision、sheets（复用PublishItem） | action、frozen_scope、preview_only、ready_to_confirm |
| summarize_session | Student/Tutor/Teacher，2 | source_kind、source_id；教师可选target_student_id | summary_id、revision、summary≤200、topics、unresolved、source_range、truncated |
| memory_student_get | Student/Tutor/Teacher/Parent，1 | memory_type=all/diagnoses/learning_plan；Student固定本人，其他角色单生Target | diagnoses≤5、active_plan、profile、scope、basis_hash、cache_status |
| memory_teacher_get | Teacher，1 | teacher_id可选且必须等于本人 | teaching_style、difficulty_preference、class_config、configured、source、cache_status |
| generate_parent_report | Teacher，5 | 学生ID/姓名（沿用Target）；week_start可选 | preview_id、revision、facts、summary≤200、detail≤1200、suggestions≤3、preview_only=true、sent=false |
| weekly_digest | Student/Teacher/Parent，2 | week_start可选；Teacher/Parent使用单生Target，Student固定本人 | period、facts、summary≤400、suggestions≤3、scope、basis_hash、preview_only |

字符串question/problem/student_input上限分别按现有300/8000/8000设置，level枚举为junior/senior/default，只影响表述不伪称正式年级。列表、来源和文字长度在Schema处限制；OCR选择最多100份，详情分页默认20最大100，不把展示第一页当作全量范围。actor和run由上下文传入，不在模型参数中接受身份。limit仅为旧Query兼容字段时保留原1–5且不得扩大结果范围。

旧chemistry_tutor的query/limit继续有效；simulate_experiment旧query规范化为experiment_name，冲突值拒绝。Teacher模式目标学生仅为已验证的当前任教对象，Student不接受任意target_student_id；Tutor复用实际教师身份校验。没有目标的教师通用讨论可总结，但所有会话摘要均不得写成学生画像。两个记忆工具不调用模型、不执行正式业务重算，也不接受模型传入的新画像/教师偏好数据。

沿用Teacher持久参数指纹/别名/限次，Student保留整轮最多4个工具执行和原Provider预算，新增单工具上限只是更严格约束。源状态变化即使参数相同也须在回读时标过期，不能复用为新依据。已派发外部请求中断后不自动重新付费；显式新运行重试按原策略处理。

### 3. 四步教学是可恢复状态，不是一次吐出全解

`step_by_step_solve`内部题型模板：

| subject | 四步 |
|---|---|
| ionic_equation | 判断可拆物质→写离子形式→去旁观离子→学生检查原子/电荷守恒 |
| stoichiometry | 提取已知→选择关系/公式→列关系式→学生计算与单位自检 |
| redox | 标化合价→找升降→电子守恒关系→学生复核系数 |
| equilibrium | 确认体系→分析扰动→建立三段式→学生检验结果 |
| periodic_law | 位置→结构→性质推断→学生解释依据 |
| organic | 识别条件/官能团→转化关系→逆推候选→学生验证约束 |
| general | 明确所求→整理已知→选择方法→学生自检 |

将原文不足四段的专题补为“学生自检”，不伪造新实验/证据。主题不明先澄清，不能由模型随意推定反应。状态绑定StudentConversation、账号、当前题目引用/内容指纹、subject和revision；所有推进必须绑定一个新的真实user消息ID。模型不能设置step/complete=true。重复同消息/旧revision返回原结果或409，每回合最多推进一格，回答有误停留；完成只是辅导状态，绝不改正式掌握/题目提交。

复用 `context.resolve` 的答案可见性与当前题版本。更换题目新建状态，不将旧题结果注入新上下文。服务端调用模型只取结构化feedback/next_question/是否需澄清，不能执行其输出的任意动作。Student/Tutor保持引导，不完整代劳计算；Teacher的chemistry_tutor可给教研分析。

### 4. 内容验证与单一SSE正文

中性分子式配平在受限解析域内使用精确有理数线性求解并归一化最小正整数系数，复用现有atoms/完整方程式解析和audit；约束最多20种物质、20类元素、系数及矩阵规模/运行时间有界。无正解、多维自由解、离子电荷、复杂结构返回需核对，不用LLM猜一个计数“通过”的式子。原audit的warning保持，生成文字遵循现有公式规范化，不改SMILES/代码。

draw_molecule不引入RDKit、图片生成或结构渲染；名称/式不一致和异构歧义澄清，模型连接描述标待核对。simulate_experiment是结构化教学模拟，模型不具备实际仪器或测量工具。

生成型辅导工具输出可显示的canonical_text与结构数据。若当轮工具已形成单个有效教学回复，运行时把canonical_text通过原text_delta通道输出并持久成assistant消息，不再额外调用最终LLM改写；工具卡只显示步骤/来源/状态元数据。多工具观察还需综合时由一次最终正文承担展示，卡不重复展示同段正文。一个回合不能通过多个辅导调用输出多条下一问题。保持原tool_call/tool_result/phase/completed、sequence与重连合同；不输出内部Thought全文。

选择此方式以落实29号§22的去重意图，不能简单停止所有后续SSE导致学生只看到空白。原普通检索工具仍保留原总结路径。UI只使用受控公式/纯文本组件，不接受工具返回任意HTML/脚本/导航路径。

### 5. OCR使用原材料与动作，不造第二套成绩

上传仍走原multipart `POST /api/ocr/batches`，工具仅引用batch/page/sheet ID。权限沿用 `ocr_common.batch_guard/sheet_guard`，`purpose=answer_sheet` 才允许扫描答题卡与批改。scan.operation=status纯读，start调用原recognize；服务器由运行/调用标识派生request_key。成功只代表任务或识别阶段，不代表已批改/保存。前端轮询走原有权批次/动作读取接口，不用模型反复调用进度工具消耗每轮额度。

原管线仍为prepare→document→OCR兜底→extract→页面核对/分组→grade→逐题复核→publish，各层job与批次session_state分别展示，不合并为一个虚假的百分比。读取状态可恢复，外部工作任务重试/取消沿用原worker策略，新工具不另加自动重试。

extract_formula从指定page当前revision的text和OCREvidence.lines提取公式片段及可用location/confidence；保存证据中缺少独立公式结构时只能返回原文片段候选和needs_review，不能编造坐标/置信度。保留带电荷/上下标的原文，LaTeX仅作可核对规范化，unsupported字符不“纠正”为另一物质。旧页OCR原文已被人工更改时以当前页为准，旧provider证据标历史，不冒充当前来源。无证据返回未就绪，纯查询不重做识别。

grade.prepare及save工具通过从 `ocr_agent.message` 提取的受限动作创建服务生成OCRAction；原聊天助手与新工具都调用该工厂。动作仍绑定本人OCRConversation/批次，工具可为本人当前批次取得或创建关联会话；它不是新教师聊天平台，不复制学生对话。

选择复用OCRAction而非再套ToolAction：一个人工确认入口，避免两张卡和两个审批状态。返回固定 `component=ocr_action`、action_kind、受信任确认/取消路径及15分钟有效期；现有OCR页面挂载并渲染该卡。模型不能传入confirm。grade确认调用原start_grading，save确认调用原publish_batch。

修订模式复用PublishItem中的mode/record_id/record_fingerprint/reason；动作fingerprint补齐当前试卷配置/冻结题目、目标考试记录及sheet指纹，避免只检查sheet而遗漏其他正式修订。确认时重新调用publishable；模型不设置observed/confirmed/final_score。按原每学生事务保存和真实部分回执，不承诺全班原子提交。

处理崩溃窗口：动作ID作为每份publish_one的request_key，执行前持久executing；重复确认重用已保存OCRPublication，失败项不自动换新attempt。保存副作用已提交而动作回执未写时，恢复确认可按原scope/动作ID重建回执，核对权限后继续剩余确定项。并发重复确认需领取动作租约或CAS，禁止两个执行者各自重建新request_key。旧OCRAction确认路由同样使用改进后的共享流程；保留旧scope的兼容处理，不能将缺新指纹的历史pending动作静默升级为新授权（要求重建卡）。

恢复必须先按原动作ID的Publication识别已完成项，校验未完成材料及已有正式记录；仅放行本动作自身已记录提交引起的batch.revision变化，不能因为恢复就忽略外部修订，也不能因自己的首份提交增加batch.revision而让所有剩余份永久冲突。grade确认同样用动作ID派发幂等原任务；已开始的批改任务通过原查询读取，不能换新request_key重复付费。

### 6. 按文档读取正式记忆，会话摘要独立

新增拟定业务表：

- `agent_tutoring_states`：账号/学生/对话、题目指纹、subject、step、revision、last_user_message_id、最近反馈及状态。
- `agent_session_summaries`：UUID、账号、可选目标学生、source_kind/source_id、源消息/调用范围、basis_hash、policy_version、summary/topics/unresolved、revision、truncated、生成状态。
- `agent_content_previews`：report/digest类型、账号/学生、period、facts、interpretation、basis_hash、scope、revision、生成状态/失败码及持久调用来源；同一调用/依据唯一约束。

摘要Student源为本人StudentConversation成功消息；Teacher/Tutor源为本人ToolRun中已完成的内容辅导观察/其服务端冻结提问，排除OCR原始材料、教师私注、管理结果、自身总结调用及运行中/失败调用。Teacher不能以任教关系读StudentMessage。范围最多最近20条，每条截断120字符，输出≤200字符；source_range/truncated明确本次不是完整全历史回顾。摘要仅作为本人对话内容持久回读，不自动进入学生长期记忆，不建立主题/困难/待回顾事项的学生画像。删除源对话使其摘要失效，与无关正式诊断/计划无关。

不注册update_student_profile，不创建agent_tutoring_profiles，也不增加写画像API或对应tool_intent。正式学生姓名、障碍分布、累计练习数等档案每次请求从当前有权数据库投影获取；成绩、诊断、掌握度和活动计划仍由原业务维护。模型和学生自述都不能修改这份档案。

memory_student_get复用正式诊断/学生计划服务，先按当前权限过滤再取最近最多5条有效诊断；包括来源ID、时间、明确的旧三维/四类标识。当前计划仅返回有权的active计划安全字段，draft/archived不标当前计划。Teacher/Tutor的诊断限本人管理考试，计划限本人教师来源或本人负责的个人计划来源；不在范围的计划明确不可读取。Parent只用当前孩子绑定/epoch的安全投影，Student只读本人。不得为了读记忆付费重新诊断或从聊天生成新诊断。

memory_teacher_get仅Teacher persona读取实际教师本人已保存的教学风格/难度/班级配置；引用teacher_id只作一致性检查，不能切换身份。只读白名单字段，无配置返回configured=false和空字段，不从聊天补造偏好，不新增偏好编辑功能，更不暴露供应商密钥或账号配置。

AsyncSqliteStore保存从正式业务产生的最近诊断/当前计划引用和已有教师偏好派生缓存，沿用原memory.profile/refresh的正式事实机制。新增不同角色读取时使用按学校、实际actor、目标、persona及Parent epoch隔离的投影缓存，不能将学生全量旧缓存直接供Teacher/Parent使用。命中缓存仍检查正式basis_hash/版本与当前权限，以数据库为准；缓存写失败best-effort返回database_fallback，不阻塞辅导，不覆盖正式表，也不把摘要写进该缓存。无需为缓存另建学生画像业务表。

Student工具上下文补齐当前run/真实user消息ID、auth_version及存活检查回调，与Teacher上下文分别适配。在模型调用后写辅导状态/会话摘要前重查运行存活、源指纹与权限，取消后迟到结果不提交。读取记忆时重查当前账号/对象/epoch；改分或启用计划使旧basis失效。删除对话只处理摘要，不删正式诊断/计划；不新增私有聊天Chroma索引。

选择显式总结而非本期把原20条上下文改成无限消息自动摘要；后者会扩大模型预算和旧SSE行为，不是此次工具清单的必要变更。独立工具总结不取代原正式记忆服务。

### 7. 家长报告预览与周摘要采用角色事实投影

Teacher报告/周摘要用 `agent_learning` 同一任教考试/练习范围及安全诊断；Parent只用当前孩子 `parent_evidence.snapshot`；Student用本人正式student_evidence来源按同一完整周过滤。身份、学生定位、Parent单孩子binding/access_epoch复用现有guards，网络等待后重查。教师报告标scope=teacher_managed，不能伪称全部学情；家长不能看到其他班级统计、原题/答案、教师备注或StudentMessage。

统一周界为Asia/Shanghai周一00:00至下周一00:00右开，默认上一完整周；week_start沿用现有已结束周校验。事实包含来源样本/正式满分正确率、可得对照、薄弱知识点、证据截止时间；不把部分得分率和满分正确率混用，不把无记录写成没学习。需要的通用事实及数字校验从既有服务提取为纯函数，保留旧输出。

从现有parent_reports提取可复用的通俗解释/事实数值验证，不调用enqueue/process_one/schedule，因此不更新WeeklyReport.head_revision、不emit通知。报告采用preview_only=true、sent=false和固定parent_report_preview组件合同；需要发送属于后续独立任务，本次没有“发送完成”按钮。weekly_digest≤400字符+最多3建议，结构事实与原weekly_report≤200字分别保留。

无正式样本时返回安全事实和明确限制，不生成虚假进步；AI不可用保留事实及ai_state=unavailable，不宣称自然语言报告生成成功。外部调用前冻结facts/basis_hash，返回后重查正式修订、目标及epoch；变化则stale/409要求重新生成，权限撤销不能返旧结果。所有数值结论需来自事实，摘要不能创造排名、成绩或病理性标签。

### 8. 最小用户入口与验收

- 学生沿用StudentChat/StudentToolCard，在现有消息入口增加“总结本次辅导”和查看摘要来源的受控入口，不增加“保存为画像/辅导记忆”按钮。分步卡显示步骤/待回应，正文只有一份。
- 总结按钮使用向后兼容的可选结构化tool_intent（仅summarize_session）及来源版本，经原消息入口生成持久StudentRun直接派发，仍记调用/预算/SSE；源会话由路由/账号确定。拟定只读 `GET /api/agent/session-summaries/{id}` 与辅导状态读取；不增加tutoring-profiles接口。记忆读取由对应白名单工具提供，不额外开放写画像入口。
- 教师工具API提供新Schema与可回读结果；OCR已有页面读取关联Agent动作卡并通过现有确认/取消接口执行，逐题编辑仍在原工作台。报告/周摘要以JSON固定组件合同验收，不借此新增教师聊天平台。
- Browser验收用隔离合成库及可控OCR/模型响应，覆盖学生四步→总结→刷新/删源，正式诊断或活动计划变化→新会话读取最新记忆，以及教师上传→扫描→公式→建议→逐题核对→Agent正式保存→原成绩/诊断，另对账预览报告无通知副作用。
- 后端逐场景映射应覆盖全部15项、角色组合、当前范围、重复/并发/取消/过期、未知外部结果、真实状态与失败；回归原题库14管理工具、学生Agent/SSE、个人/教师计划、OCR旧卡、家长绑定/周报/通知。

## Risks / Trade-offs

- [LLM可能越过教学步骤或描述错误结构] → 结构化校验、真实消息绑定的步进CAS、单一提示输出、异构歧义/验证范围标记；正式证据始终隔离。
- [现有方程式解析域有限] → 仅完整支持的中性分子式精确配平，离子/复杂结构明确需人工核对，不能把audit warning升为passed。
- [OCR确认后素材或成绩改变] → 版本+sheet/试卷/目标成绩联合指纹，确认和逐份发布都重查，CAS/动作租约及Publication唯一键恢复。
- [教师/家长摘要泄漏学生私聊或越权事实] → 来源按实际账号隔离，Teacher事实范围显式，Parent绑定epoch，缓存/历史同样重查，不用聊天训练正式画像。
- [生成报告误触原自动发布] → 只抽纯事实/解释验证服务，强制副作用计数测试，不调用现有发布调度入口。
- [记忆缓存失败或正式依据变化后仍残留] → 正式业务DB版本为准、best-effort回退、按角色/epoch隔离；删源只失效独立摘要，不影响正式学情。
- [同步生成与调用预算] → 原Provider/工具预算、内容/条目上限、先释放读事务再网络IO；不引入未授权批量后台模型任务。

## Migration Plan

1. 实施前重新确认Alembic head、现有注册表/接口及工作区未提交内容；不得修改既有0001–0013迁移。若head仍0013，追加0014创建新派生表、来源约束和索引；OCR动作租约需要字段时在同一兼容迁移追加，不重建正式作答。
2. 空隔离库与带旧学生对话、OCR草稿/已发布记录/旧动作、正式记忆、个人/教师计划和家长周报的隔离库升级，对账原ID/内容/进度/发布版本及外键，验证旧卡需重新核对的明确提示。
3. 部署先停服务/worker并做数据库、WAL及私有资源/Agent存储一致性备份，显式迁移后启动、核对工具白名单和OCR worker；规划/开发均不自动升级正常业务库。
4. 回滚优先恢复停服备份及匹配代码/存储。降级仅在无新辅导状态/摘要/预览以及无新增动作数据需要保留时允许；否则明确拒绝有损downgrade。本期不新增学生画像表，旧正式OCR成绩和原画像不因撤下新工具被删除。
5. verification.md记录参数/场景映射、业务副作用计数、测试/浏览器证据与真实供应商边界。默认合成fixture，不读取正常业务库；真实外部请求要单列待验证并核对授权，不能沿用旧学生demo的一次授权。
