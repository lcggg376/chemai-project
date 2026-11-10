# Agent 出题与题库七工具

实现依据：`4.产品设计/29-Agent对话系统设计.md` §3.2 的前七项，以及本次明确要求。工具位于 `app/agent/tools/`；`teacher.REGISTRY` 与原学生 `student.REGISTRY` 隔离。包根继续导出旧学生调用接口。

本次交付为可供 Agent 编排器调用的工具层和 JWT API；教师完整聊天页面、SSE 会话、考试列表、文件导入/DOCX 不在本次范围。`show_exam_workbench` 返回固定面板协议，前端消费者需按协议显示已有工作台，不执行模型提供的 HTML。

## 身份、调用与恢复

所有以下入口要求有效教师 JWT；Tutor 是教师账号的行为配置，不是新认证角色。教师/学校/权限由服务端确定，工具参数不接受 `teacher_id`、`school_id`、`approve`、`confirm_review`。学生和家长原有联网工具保持原注册。

1. `GET /api/agent/tools`：读取七项工具的 `input_schema`、`output_schema`、描述、角色、限次及确认属性。
2. `POST /api/agent/tool-runs`，正文 `{"persona":"Teacher"}`（也可 Tutor）：返回 `run_id`、到期时间。每账号每分钟最多 12 个新运行，每运行有效 15 分钟。
3. `POST /api/agent/tool-runs/{run_id}/calls`：提交 `{"call_id":"call-001","tool":"list_banks","arguments":{}}`。编排器应为同一次调用保留 call_id，不应为绕过次数限制自动创建新运行。
4. `GET /api/agent/tool-runs/{run_id}`：回读调用观察、持久草稿、待确认动作。原派发进行中/未知中断返回 `in_progress`，不会自动重复付费生成。新调用标识最多 64 个，重复参数建立别名并复用观察，不额外消费工具次数。

同一 call_id 携带不同规范参数返回 HTTP 409。首次执行前在 SQLite 短事务内预占调用；外部请求不持数据库事务。逻辑单次工具活动预算 120 秒，Provider 另有请求/响应预算。缓存搜题回放时再次检查当前权限及内容，分享撤销和旧版本题干不再返回。列表/工作台等观察为当次快照，当前状态可通过原业务查询接口刷新。

统一结果：

```json
{"status":"ok","tool":"list_banks","data":{},"error":null}
```

`status` 为 `ok/partial/not_found/pending_approval/needs_selection/invalid_arguments/limit_exceeded/in_progress/unavailable/error`。`data` 在正常/部分成功时符合该工具的 output_schema；参数及服务错误时可为空对象。身份错误返回 HTTP 401，误角色 403，无权对象 404，版本/审核/审批冲突 409，入口限流 429。错误不回显密钥、内部推理或供应商原始报错。

## 七项参数和返回

### search_exam_bank（每运行 3 次）

输入均可选：`keyword`（最多200字符，非空时须超过2字符）、`knowledge_points`（最多20个非空标签，全部精确匹配）、`difficulty`（easy/medium/hard/competition）、`question_type`（choice/fill_blank/calculation/experiment）、`year`（1900–2100）、`count`（1–20，默认5）。

```json
{"keyword":"氧化还原","knowledge_points":["氧化还原反应"],"difficulty":"medium","question_type":"choice","count":5}
```

返回 `items`、`external`、`tiers`、`year_note`、`truncated`。每个本地题目含题目标准字段，以及 `question_id/source/readonly/match(keyword或vector)/exam_year/audit_status`。题目标准字段为 `content/question_type/options/answer/analysis/difficulty/knowledge_points`，options 为四个字符串或 null。

按本人及仍有效的只读分享范围进行 SQL 字面关键词检索→Chroma 语义补充→不足3条且有关键词时真实联网补齐。外部候选结构与 web_search 相同，不伪造完整题干或答案。内部联网调用也计入 web_search 的2次额度。旧业务数据没有可核验逐题考试年份，`exam_year=null`；严格 year 条件不会用题库年份标签猜测匹配。

语义候选最多5000条，超出时 `truncated=true`。Chroma 按当前账号候选及内容 hash 查询，并在输出前重新检查 SQL；不是全校无差别召回。缺配置、索引损坏、Embedding失败均明确记录到 tiers，已有关键词结果保留。

### generate_questions（每运行 5 次）

必填 `knowledge_points`（1–20个标签）；可选 `difficulty`（easy/medium/hard，默认medium）、`question_type`（上述四类，默认choice）、`count`（1–10，默认1）、`variant_qid`（本人原题ID）。变式的知识点、难度、题型须与原题相同。

```json
{"knowledge_points":["氧化还原反应"],"difficulty":"medium","question_type":"choice","count":2}
```

返回 `drafts/failures/reference_ids/component="exam_workbench"`。每份草稿包含 `draft_id/revision/question/audit_report/content_hash/saved_question_id`；失败包含 `index/error`。部分成功返回 partial，成功草稿持久保留，不自动重做已成功项。Provider预算耗尽可能形成部分结果。

流程：权限内 RAG 参考→Provider 生成→保护代码/SMILES片段→统一数学区箭头→常见裸化学式下标 LaTeX→QuestionData 字段校验→原四维规则审核。原样重复题目/变式拒绝；生成不会增加正式 Question 数量。blocked 草稿可修改，但不能保存；审核 warning 仍需要教师核对。

### save_to_bank（每运行 1 次，需核对确认）

输入 `drafts`（最多10个 `{draft_id,revision}`）和/或 `question_ids`（最多20个本人已存题ID）；目标提供 `bank_id` 或 `bank_name` 二选一。可选 `create_bank`（严格布尔，默认false；新建须明确名称）、`description`（最多5000字符）。

```json
{"drafts":[{"draft_id":"草稿UUID","revision":1}],"bank_id":12}
```

返回 `{action_id,state,preview,candidates,receipt,expires_at}`。正常准备为 `status=pending_approval,state=pending`；同名歧义为 `needs_selection` 和候选题库，不会猜测目标。preview 包含目标、题目内容和审核报告。调用工具本身不入库。

教师核对后由可信界面调用：

```http
POST /api/agent/tool-actions/{action_id}/confirm
Authorization: Bearer <JWT>
Content-Type: application/json

{"approve":true,"reviewed_warning":true}
```

取消使用 `{"approve":false}`。`reviewed_warning` 仅存在于教师确认接口，不能作为模型工具参数。blocked 始终拒绝；修改草稿、题库成员/名称或分享范围后旧动作409，须重新准备。成功 receipt 含 `bank_id/question_ids/saved/path/index_state`，新AI题来源由服务端固定为ai，已有题只加成员。题目、成员、新建库和回执同事务提交；确认重放返回原题目ID。向量同步失败不回滚已保存题目，下次搜索按当前SQL快照自修复。

### show_exam_workbench（每运行 3 次）

可选 `bank_id/bank_name/question_id/draft_id/knowledge_points/difficulty/question_type/variant_qid`。知识点、难度、题型为预填参数；题库和原题只能引用本人对象。默认显示本工具运行最新持久草稿，显式 draft_id 可查看本人旧草稿。

返回 `component="exam_workbench"`、`path="/workbench"`、`state`（bank/question/draft/bank_selection_required）、`prefill`、`candidates`、`browser_unsaved_state="unknown"`、`automatic_generation=false`、`automatic_save=false`。此工具仅读取并输出固定组件合同；不能知道或覆盖浏览器未提交内容。

### list_banks（每运行 1 次）

输入默认 `{}`；可选 `offset`（默认0）、`limit`（1–100，默认20）。返回 `{items,total,offset,limit,next_offset}`，每项含 `bank_id/name/question_count/created_at/is_system`，仅本人题库。后续普通分页可调用既有 `GET /api/banks?offset=...&limit=...`，不会将第一页宣称全部。

### delete_bank（每运行 1 次，需审批）

输入仅 `{"bank_id":12}`。返回与 save_to_bank 相同动作格式，preview 含库名、题数、分享影响及“题目实体保留”说明。系统题库拒绝；教师确认/取消 API 与上述一致，15分钟有效。

执行复用原题库文件夹删除服务，仅删除本人文件夹及成员/分享关系，保留 Question、其他题库关联、考试快照和学习引用。成功 receipt 为 `{deleted_bank_id,questions_preserved:true}`。动作重放不按同名重新定位另一题库。

### web_search（每运行 2 次）

输入仅 `{"query":"高中化学氧化还原教学资源"}`（3–1000字符）。返回 `query/items/retrieved_at/summary/summary_status/candidate_only/providers`。items 为 `{title,url,snippet}`；summary 最多400字符，状态为 ok/unavailable/empty。真实来源可以在摘要模型失败时保留，整体标 partial。未配置搜索不会生成模拟链接。

来源 URL 限公开 HTTPS，禁止跟随服务端重定向；不下载网页或执行来源指令。支持多路搜索聚合及URL去重，摘要只依据实际结果，不能当作真题出处证明。

## 草稿与动作回读

- `GET /api/agent/tool-drafts/{draft_id}`：本人草稿和审核。
- `PUT /api/agent/tool-drafts/{draft_id}`：`{"revision":1,"question":{...标准题目字段...}}`，重新规范化/审核，版本递增，旧确认失效。更新后的草稿可在新工具运行中准备保存。
- `GET /api/agent/tool-actions/{action_id}`：本人冻结预览、状态、到期时间和回执。成功和取消动作不会再次执行。

这些路由供可信Agent适配器/已有编辑器调用，不属于模型的额外工具。

## 配置、迁移与验证边界

模型复用 `LLM_BASE_URL/LLM_MODEL/LLM_API_KEY` 和现有 `AGENT_PROVIDERS_JSON` 健康/故障切换，审计复用现有脱敏JSONL队列。

搜索默认兼容 `STUDENT_SEARCH_BASE_URL/STUDENT_SEARCH_API_KEY` 的聚合服务；请求 `POST {"q":"...","limit":5}`，响应 `{"items":[{"title":"...","url":"https://...","snippet":"..."}]}`。也可显式配置 `AGENT_SEARCH_PROVIDERS_JSON`，最多3个同协议服务，例如：

```json
[{"url":"https://search.example/search","api_key_env":"CHEM_SEARCH_KEY"}]
```

Embedding 显式设置 `AGENT_EMBEDDING_BASE_URL/AGENT_EMBEDDING_MODEL/AGENT_EMBEDDING_API_KEY`，请求兼容 `/embeddings` 的 `{model,input:[文本]}`，响应 `{data:[{index,embedding}]}`。不会自动下载嵌入模型。私有 Chroma 位于 `AGENT_STORAGE_DIR/question-chroma`（默认后端data/agent-private），只嵌入题干、选项及知识点，不嵌入答案/解析，不创建独立知识条目。

新增依赖 `chromadb==1.5.9`，新增迁移0012（三张工具状态表）。部署时停服务并备份，加载项目 `.tools/env.ps1` 后在后端显式执行 `python -m alembic upgrade head`。开发验收只使用临时隔离库，未升级正常业务库。

自动验收使用隔离SQLite、真实本地Chroma和HTTP协议替身；本次未向真实模型/搜索/Embedding服务发送教学或业务数据，真实供应商效果未验收。详细命令和场景见对应OpenSpec变更的verification.md。
