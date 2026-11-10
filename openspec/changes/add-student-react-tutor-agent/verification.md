# 学生ReAct Agent验收

## 当前范围修订

用户最新要求“按照文档逻辑执行，先不要新增”。已撤回独立lookup_knowledge、knowledge.json七类条目、knowledge.py知识向量索引、审核门、Embedding配置与未使用的Chroma依赖声明。知识问题复用29号的chemistry_tutor、六类专项辅导及web_search；未新增替代检索实现。原2.2审核待办已取消，任务2.2和7.3更新为本次撤回及回归验证，不能将其继续解释为待人工审核。下方全量662/前端71/真实供应商记录属于此前实施阶段的历史结果。

本次回归：前端学生路由/SSE四项通过，生产构建通过；后端相关检查结果补记于文末。OpenSpec严格校验通过。

范围：本变更原28项任务及用户确认的6项扩展；后端核心在`chemai-backend/app/agent/`。正常业务库未升级，验收只使用pytest临时库和`qa-artifacts/student/agent-react-20261110.db`合成库。保留工作区原有ReviewWorkbench及OCR/复习/学生旅程测试改动，未提交Git或归档变更。

## 依赖与实际入口

- Alembic基线0010，新增0011；旧对话协议默认1，新聊天协议2；升级测试保留旧ID/文字并执行Alembic metadata check。
- 学生 `/student/practice/sessions/{id}`、`/student/review?session={id}`、`/student/wrong/training/{id}`均复用PracticeWorkbench，题目旁打开内嵌StudentChat；关闭无需路由往返，保存草稿而不提交。
- `StudentConversation/Message/Run/ChatEvent`及JWT/对象守卫复用；新增StudentToolInvocation。模型与工具网络调用不持写事务。
- AsyncSqliteStore 3.1.3用于长期记忆。此前安装和测试过ChromaDB知识索引，但该额外模块及依赖声明现已撤回；不把旧向量测试作为当前能力证明。未为清理这次代码而卸载共享虚拟环境中的包。

## 自动检查与浏览器证据

- `python -m pytest tests/test_agent.py tests/test_student.py`：最新66项通过（14项Agent、52项原学生合同）。迁移、练习和复习另有相关通过记录；全量套件结果见下方最终结果。
- 全量 `python -m pytest -q`：662 passed、1 skipped（原真实服务条件测试）、1条Starlette弃用警告，耗时555.66秒。后续小范围改动再跑相关Agent检查，最新16项通过；学生相关52项已在记忆变更后复验通过。
- `node --test --test-isolation=none chemai-frontend/tests/*.test.js`：71项通过。关闭Node测试隔离以适配当前Windows子进程限制，不改变测试断言。
- `npm run build --prefix chemai-frontend`：生产构建通过。
- `node chemai-frontend/tests/agent-e2e.cjs`：真实浏览器+本地FastAPI+隔离SQLite，AI使用显式合成夹具。记录在`qa-artifacts/student/agent-react/results.json`，截图`review-tutor-mobile.png`与`history-desktop.png`，页面错误为空。
- 浏览器覆盖三种题目上下文/草稿返回、逐步工具卡、正文不重复、跨登录历史、断流重连不重发、停止未完成，以及非正式检查不提交作答。服务已停启并用同一隔离库继续验收。

## 逐场景映射

下表的“测试”指`tests/test_agent.py`（A）、`tests/test_student.py`（S）、`tests/test_student_migration.py`（M）、前端student.test.js（F）与agent-e2e.cjs（B）。模型风格是可测行为目标，夹具不能证明任意自然语言下的准确率。

| 能力/场景 | 验证依据 |
|---|---|
| ReAct：诊断后推荐 | A：observation_drives_next_action；B；真实DeepSeek连续两工具 |
| ReAct：无需工具的交流 | A：direct_conversation_needs_no_tool_and_memory_failure_is_not_fatal |
| ReAct：从复习进入再返回 | B：review context and draft restored，无正式提交 |
| ReAct：上下文失效或切题 | A：context_visibility_dedup_and_revision，服务端重读引用与版本 |
| ReAct：循环调用和参数注入 | A：repeated_calls_are_cached、strict_contract_and_registry |
| ReAct：缺少供应商能力 | S：missing_ai_real_failure；A：provider故障、协议与预算 |
| ReAct：工具后断流重连 | B：disconnect reconnects same run；F：逐字节UTF-8/CRLF解析 |
| ReAct：跨登录查看历史 | B：new login restores private conversation；A/M旧记录升级 |
| ReAct：停止与账号撤销 | B停止；S：run_lease_and_late_result_guard、expired_worker |
| ReAct：限流与日志失败 | A：gateway_limit_idempotency、audit_disk_failure |
| ReAct：新会话与证据变更 | A真实AsyncSqliteStore命名空间/版本刷新与故障回退；S正式证据改分回归 |
| ReAct：主服务失效 | A：provider_failover、circuit_open_half_open，HTTP夹具；真实主服务单独通过 |
| ReAct：部分正文失败 | A：no_splicing，输出正文后不访问备服务 |
| 工具：当前题目与猜测ID | A：context_visibility、strict_contract；S他人会话404 |
| 工具：概念问题使用已有辅导 / 资料服务未配置 | A：concepts_use_document_tutors_and_sources_use_search，确认独立工具不再暴露，七类既有辅导可用，搜索失败不虚构来源 |
| 工具：冷启动与待复核 | S：formal_partial_scores、missing_ai；A无正式数据返回insufficient |
| 工具：正式证据查询 | A诊断工具实际查询；S报告证据口径与改分 |
| 工具：查询推荐不改变进度 | A正式表计数不变；B三种入口submitted_count=0 |
| 工具：没有可用题源 | A诊断后推荐的空题源结果；不扩大到教师私库 |
| 工具：未提交题求直接判分 | A引用投影不含answer/analysis；S注入/隐藏答案与正式表不变 |
| 工具：已开放题目检查 | A有类型非正式反馈；S原正式成绩开放时机；B非正式检查 |
| 工具：自带题目依据不足 | A答案检查只返回feedback/error_location/next_hint，无正式分字段 |
| 工具：材料提示注入 | A严格参数/身份拒绝；S hidden_answers_or_writes_learning_results |
| 原额外知识向量检索 | 已按用户最新范围撤回，不再作为本变更需求或待验收项 |
| 原合同：历史恢复和删除 | S：cancelled_chat_deleted_conversation；B刷新/重登 |
| 原合同：越权会话与并发发送 | S：self/role boundaries、lease_and_late_result_guard；A幂等 |
| 原合同：学生索要未完成作业答案 | S：hidden_answers_or_writes_learning_results；A当前题投影 |
| 原合同：诱导跨角色工具 | S注入边界；A未知工具/额外student_id拒绝 |
| 原合同：分块事件与重连 | F：split UTF-8、CRLF、事件边界；B断线恢复 |
| 原合同：双击发送和冲突内容 | A/S幂等同键复用与409 |
| 原合同：停止后供应商迟到 | S：run_lease_and_late_result_guard，部分文字保留 |
| 原合同：无模型或重启中断 | S：missing_ai、expired_worker_does_not_auto_reexecute_paid_work |
| 原合同：手写化学式识别不准 | S：private_photo_requires_explicit_confirmation，原核对流程保留 |
| 原合同：不支持文件与越权附件 | S照片格式/大小/像素与对象权限测试 |
| 原合同：资料搜索未配置 | S原真实服务错误、工具显式unavailable，无虚构引用 |
| 原合同：跳转卡和恶意外部目标 | S受限导航；前端固定学生路径白名单、studentNext与F路由检查 |

## 真实供应商验收

用户明确授权仅发送本合成库student-demo学情至`https://api.deepseek.com`的`deepseek-flash`。请求预览为`external-request-preview.json`，不含密钥。首次受限网络连接失败，提升执行被自动审批拒绝后先生成预览；用户明确授权后重试。

真实第一次工具成功而第二次HTTP400，定位为当前DeepSeek默认思考模式要求工具轮次回传reasoning字段。本实现对官方端点显式禁用该模式，保留ReAct结构化决策，不存储/输出内部思考；回归见A的deepseek_tool_protocol测试。依据：[官方工具思考模式说明](https://api-docs.deepseek.com/guides/thinking_mode/)。

修复后真实运行run_id=9成功：diagnose_weakness(ok)→recommend_practice(ok)→真实增量正文，模型请求4次；首正文19.14秒，总28.547秒，AsyncSqliteStore状态ok。数据保存在`qa-artifacts/student/agent-react/real-model.json`。未宣称达到3秒目标；未用真实外部备用服务制造故障，多Provider故障切换由确定性HTTP夹具验证。

## 当前交付状态

独立知识条目及人工审核待办已按用户要求撤回；普通化学辅导不再依赖这些材料，也不会提示条目待复核。29号文档的题目向量检索不等同于本次撤回的知识库，本轮未另外新增。变更不在本轮自动归档，正常业务库未升级。

本次撤回后的后端回归：python -m pytest tests/test_agent.py tests/test_student.py -q，68 passed（35.57秒），仅一条既有Starlette弃用警告；前端学生路由/SSE 4项和生产构建通过。
