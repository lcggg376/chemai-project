# 学生化学 Agent

核心在 `app/agent/`：`gateway.py`限制新聊天请求，`runtime.py`运行单Agent ReAct，`tools.py`提供学生工具，`context.py`校验学习引用，`provider.py`适配模型与故障切换，`memory.py`使用AsyncSqliteStore，`audit.py`写脱敏审计。

学生在练习、间隔复习、强化题目中点“问问助教”，可携带当前题目和草稿打开弹窗；关闭后继续原题。助教分步提示，不代替教师正式批改，聊天反馈不会更新成绩、掌握度或错题状态。已有 `/student/chat`、照片文字确认及历史对话继续可用。

## 模型与健康

主服务沿用 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`。必须支持Chat Completions结构化工具调用与真正的正文流；决策请求非流式，最终正文流式，不将完整答复切片伪装成流。

可在后端私有 `.env` 配置有序备用服务，密钥放独立环境变量：

```dotenv
AGENT_PROVIDERS_JSON=[{"name":"backup","base_url":"https://your-provider.example/v1","model":"your-model","api_key_env":"AGENT_BACKUP_API_KEY"}]
AGENT_BACKUP_API_KEY=自行填写
```

不在前端、日志或聊天存储密钥。每个上游请求失败可尝试下一服务；连续3次失败后熔断60秒。正文一旦流出，断流只标未完成，不切换拼接另一份答案。所有调用受同轮最多4次新工具、6次决策、10次模型请求和120秒总预算约束。

DeepSeek官方端点显式设置 `thinking.type=disabled`；当前模型的思考模式工具链要求回传内部reasoning字段，本实现采用非思考模式结构化决策，避免将内部思考加入保留消息。依据：[DeepSeek思考模式与工具调用文档](https://api-docs.deepseek.com/guides/thinking_mode/)。

教师凭JWT可 GET `/api/agent/providers/health` 查看脱敏运行状态，POST `/api/agent/providers/probe` 主动探测（每分钟2次）。学生和家长不能访问。探测models端点成功不代表工具调用、化学质量和正文流均正常，仍需真实请求验收。

## 数据与记忆

业务SQLite仍为会话和正式学习证据的事实源，迁移 `0011` 只追加协议版本和工具调用表。SSE保持 `/api/student/chat-runs/{id}/events?after=N`，通过Authorization fetch读取；事件和工具调用ID用于去重，重连只回放，不再次调用模型。

`AGENT_STORAGE_DIR` 默认 `chemai-backend/data/agent-private`，不能设在前端dist内：

- `memory.sqlite`：AsyncSqliteStore，按学校/学生隔离；每轮由正式证据刷新摘要版本和当前计划引用。缓存失败只读权威数据库，不从学生自述推断正式成绩。
- `audit/agent.jsonl`：有界队列异步写入执行标识、耗时与状态，不记录完整参数或对话。写失败不阻塞辅导，丢弃数在健康快照展示。

工作记忆最多20条有界成功消息，情景记忆为本轮实际工具观察；失败或取消运行的助教半成品不作为成功历史输入。数据库历史不会因上下文窗口裁剪而删除。

## 化学知识辅导

按29号文档§3.3、§3.4、§6.3和§22：概念与原理问题使用chemistry_tutor，专项解题使用六类启发式辅导策略，需要外部资料时使用web_search。外部搜索只在真实配置可用时提供带来源的资料，无配置明确说明，普通辅导仍可继续。

已按用户最新要求撤回此前补充的独立知识查询工具、七类本地知识条目、人工审核门与知识向量索引。无需审核知识条目或配置AGENT_EMBEDDING_*来使用化学辅导。29号ChromaDB用于题目搜索，本轮不新增题目向量检索模块。

## 部署与回滚

1. 安装更新的requirements。已验证版本为langgraph-checkpoint-sqlite 3.1.3；python-dotenv因新增依赖升级至1.2.4。
2. 停止worker和业务服务，备份业务库、学生私有附件及整个AGENT_STORAGE_DIR；再显式执行Alembic升级至head。开发验收不自动升级正常业务库。
3. 启动后检查旧会话、三种学习入口、SSE重连/停止、正式成绩无写入及健康快照。缺配置会真实报错。
4. 回滚先停worker并终止活动运行，回退应用版本，保留新增列/表和派生存储；不要默认执行破坏性数据库降级。派生记忆可重建，恢复备份前应先保全发布后的业务数据。

## 验收

后端重点测试 `tests/test_agent.py`、`test_student.py`、`test_student_migration.py`、`test_practice.py`、`test_spaced_review.py`。浏览器脚本 `chemai-frontend/tests/agent-e2e.cjs`针对显式合成数据服务，覆盖三种学习上下文、草稿、历史、多步工具及断流/停止。真实外部模型验证结果须单列，合成夹具不代表供应商能力或化学准确率。
