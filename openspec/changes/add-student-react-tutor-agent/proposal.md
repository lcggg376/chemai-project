## Why

学生在练习、复习时需要能够理解当前题目、查询学习证据并持续追问的耐心化学老师。现有学生助教已有数据库历史与真实 SSE，但通过关键词选择固定策略，尚未实现模型根据工具观察继续决策的 ReAct 闭环，尚需接通学生查题、诊断、推荐与非正式答案反馈，并复用既有化学辅导路径。

## What Changes

- 将学生聊天执行链升级为单 Agent ReAct：理解问题并决策 → 调用受限工具 → 观察结果 → 继续决策或流式回复；普通知识交流可直接回复。
- 接通查题目、诊断本人薄弱点、推荐练习题、检查答案四类学习工具。化学知识问题按29号使用通用辅导、六类专项引导及联网资料，不新增独立知识库工具。服务端注入学生身份，复用既有学习数据。
- 练习、间隔复习及错题强化入口支持携带经校验的当前题目上下文，分步提示、等待学生表达思路，再提供针对性反馈。
- 按用户明确确认，答案检查仅提供学习反馈与必要的建议判分，不提交正式作答、不修改成绩、不触发掌握度或错题回写；未开放答案仍受保护。
- 复用 StudentConversation、StudentMessage、StudentRun、StudentChatEvent 与现有带 JWT 的 SSE API，补齐多步工具关联、历史回读、停止及重连验收；旧对话可继续使用。
- 保留现有七类辅导、实验说明、联网搜索和照片核对能力的边界，不扩展教师或家长 Agent。

本次扩展已获用户确认：增加JWT后限流Gateway、AsyncSqliteStore跨会话记忆、脱敏JSONL审计与多Provider健康检查及故障切换，核心集中在 `app/agent/`。

## Capabilities

### New Capabilities

- `student-react-agent`：学生 ReAct 执行、练习复习上下文、启发式教学、受限运行以及持久多步 SSE 生命周期。
- `student-learning-tools`：学生学习工具与既有化学辅导的输入输出、证据来源、对象权限、答案保护及非正式反馈约束。

### Modified Capabilities

无。主规格目前只有出题工作台与题目审核；`student-tutor-chat` 位于已完成但尚未同步的 `add-student-six-page-experience` 变更中。本次用新增能力补充其合同，不复制或修改该历史变更；实现与后续同步时须联合验收两者，不能移除其已有要求。

## Impact

- 后端：`app/services/student_tasks.py` 的聊天分支，新增独立 Agent 运行时、模型工具调用适配器与工具注册/执行服务；扩展 `student_schemas.py`、`student_learning_api.py`、`student_models.py`，必要时增加兼容 Alembic 迁移。
- 前端：`StudentChat.vue`、`studentStream.js`，以及学生练习、复习、强化的实际入口组件；保持当前导航、公式渲染和历史路径兼容。
- 数据：沿用 SQLite 与现有学生会话主键，追加结构化学习上下文、工具执行记录及协议版本；正常业务库不得由开发验收自动升级。
- 依赖：沿用 FastAPI、SQLAlchemy、httpx 与已有 LLM 配置，新增 langgraph-checkpoint-sqlite 的 AsyncSqliteStore；不引入GraphRAG或LangGraph执行图。供应商须支持结构化工具调用与真实流式正文，缺失时如实报错。
- 范围外：教师正式批改、考试提交、自动布置/生成练习、跨角色统一 Agent、浏览器/命令执行工具、全量29号平台与40号知识系统。

用户最新范围修订：遵循29号文档的知识辅导逻辑，撤回额外知识条目、本地知识检索、审核门与相关向量索引。29号的ChromaDB属于题目检索设计，本轮不新增替代检索模块，也不将其列为知识辅导前置条件。
