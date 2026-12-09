# 34. API 设计

> 产品设计文档 | ChemAI 智辅化学
> API 模块: 后端服务模块 (26 个路由模块)
> Agent 通道: Agent工具模块 (SSE 端点)

---

## 一、API 设计原则

### RESTful 风格

- URL 名词复数 (`/api/classes`, `/api/questions`)
- HTTP 方法语义化: GET(查询)、POST(创建)、PUT(更新)、DELETE(删除)
- 资源嵌套: `/api/classes/{class_id}/students`

### 统一响应格式

成功响应格式包含三个顶级字段：`success`（布尔值 true）、`message`（字符串如"操作成功"）、`data`（任意类型数据对象）。错误响应 FastAPI 标准格式，包含 `detail` 字符串字段描述错误信息。

HTTP 状态码：200 成功、201 创建成功、400 参数校验失败、401 未认证、403 权限不足、404 资源不存在、422 Pydantic 请求体验证失败、500 服务器内部错误。

### 版本策略

设计版本: v1.0（URL 路径中暂未携带版本号, 计划在 v2 中改为 `/api/v2/...`）

---

## 二、端点全景矩阵

31 个 Router 模块按 11 个业务域分组:

### 1. 认证与用户管理

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| auth | `/api/auth` | POST /login, POST /register | 后端服务模块 |
| user | `/api/users` | GET /me, PUT /profile | 后端服务模块 |
| teacher_application | `/api/teacher-applications` | POST /, GET / | 后端服务模块 |

### 2. 组织架构

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| school | `/api/school` | GET /, PUT / | 后端服务模块 |
| grade | `/api/grades` | GET /, POST /, DELETE / | 后端服务模块 |
| class_api | `/api/classes` | GET /, POST /, PUT / | 后端服务模块 |

### 3. OCR 与文档解析

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| ocr | `/api/ocr` | POST /recognize, POST /recognize/batch, POST /stats | 后端服务模块 |
| ocr_sheets | `/api/ocr` | POST /tasks/batch, GET /tasks/{id} | 后端服务模块 |

### 4. 考试与批改

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| exam | `/api/exam` | POST /create, GET /list, DELETE /{id} | 后端服务模块 |
| grading | `/api/grading` | POST /run, GET /results/{id} | 后端服务模块 |

### 5. 题目与题库

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| question | `/api/question` | POST /generate, POST /manual/select, GET /historical | 后端服务模块 |
| exam_bank | `/api/exam-bank` | GET /questions, POST /create-set | 后端服务模块 |
| knowledge | `/api/knowledge` | GET /cards, GET /graph | 后端服务模块 |

### 6. 诊断与学习

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| diagnosis | `/api/diagnosis` | GET /barrier/{class_id}/{exam_id}, GET/PATCH /reports/{report_id}, POST /reports/{report_id}/reanalyze, POST /reports/{report_id}/publish, PUT /config/{teacher_id} | 后端服务模块；考后后台自动生成仅教师可见草稿 |
| practice | `/api/practice` | POST /assign, POST /submit, GET /stats | 后端服务模块 |
| practice_wrong | `/api/practice` | GET /wrong/list, POST /wrong/{question_id}/master | 后端服务模块 |
| review | `/api/review` | GET /tasks?status=due, POST /complete | 后端服务模块；今日到期与逾期任务、重做提交均为最小上线要求 |

### 7. 报告与面板

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| report | `/api/report` | GET /teacher/{id}, GET /student/{id}, POST /send-to-students | 后端服务模块 |
| panel | `/api/panel` | GET /class/{id}, GET /knowledge/{kp}, GET /trend | 后端服务模块 |
| analytics | `/api/analytics` | GET /dashboard, GET /export | 后端服务模块 |

### 8. 家长与通知

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| parent | `/api/parent` | POST /login, GET /children, GET /notifications | 后端服务模块 |
| notification | `/api/notification` | POST /send, GET /list | 后端服务模块 |

### 9. 预警与日志

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| warning | `/api/warning` | GET /list, POST /resolve | 后端服务模块 |
| log | `/api/logs` | GET / | 后端服务模块 |

### 10. AI Agent

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| agent (LangGraph) | `/api/agent` | POST /chat/langgraph/stream, POST /chat/langgraph, POST /chat/langgraph/resume, POST /upload | Agent工具模块 |
| conversation | `/api/agent/chat` | GET /conversations, POST /new, GET /history/{thread_id}, DELETE /conversations/{thread_id} | Agent工具模块 |

### 11. 集成与 MCP

| Router | 前缀 | 核心端点 | 文件 |
|--------|------|----------|------|
| integration | `/api/integration` | GET /lms/config, POST /lms/test, POST /webhooks | 后端服务模块 |
| mcp | (无前缀) | MCP 工具注册端点 | 后端服务模块 |
| memory | `/api/memory` | GET /student/{id} | 后端服务模块 |

---

## 三、关键 API 详述

### POST /api/auth/login — 用户登录

**请求体**包含三个字段：`username`（字符串，如"teacher_wang"）、`password`（字符串）、`role`（字符串，如"teacher"）。

**成功响应**包含：`success`（true）、`token`（access_token JWT 字符串）、`refresh_token`（长期刷新令牌）、`user_id`（用户唯一标识）、`name`（显示名称）、`role`（角色名）。认证方式为 JWT Bearer Token（HS256 算法），Token 有效期：短期 access_token 24 小时，长期 refresh_token 7 天。

### POST /api/agent/chat/langgraph/stream — Agent SSE 流式对话

**请求体**包含：`message`（用户消息字符串如"出3道氧化还原选择题"）、`thread_id`（对话线程ID如"conv_abc123"）、可选 `context`（页面上下文）。从练习或复习题发起辅导时，`context` 必须带 `source=practice|review`、`question_id` 及对应的 `practice_session_id` 或 `review_task_id`；`user_id`、`role`、persona 均从认证与学生档案取得，不信任客户端自报。服务端先核验题目与本人当前任务的归属，再按提交状态读取可见内容；未提交前不向 Agent 提供标准答案、上次作答、错因和解析。无有效上下文时返回可恢复提示，不猜题。

**响应**为 SSE 事件流，按实际执行顺序发送 `phase`、`text`、`tool_call`、`tool_result`、`component`、`navigate`、`approval_request` 等事件，以 `done` 收束；完整事件契约见第四节。`text.content` 可分多帧输出。断流后客户端携带同一 `thread_id` 和最后收到的 `Last-Event-ID` 重连，服务端补推事件，不重新执行工具或审批动作。

**练习/复习中的 AI 辅导验收**：从当前题点“这题问 AI”后，Agent 能围绕同一道题分步提问；返回后原题位置和未提交答案仍在。冒用其他学生的 `question_id`、`practice_session_id` 或 `review_task_id` 必须拒绝。

### GET /api/review/tasks 与 POST /api/review/complete — 到期复习

`GET /api/review/tasks?status=due` 仅返回当前学生到期日不晚于今天且未完成的任务，含逾期任务；响应至少含 `review_task_id`、`question_id`、`review_level`、`next_review_at`、`is_overdue` 和提交前可见的题干及作答内容。不得返回正确答案、上次作答、错因或解析。任务数供学生“我的”统计区与到期提醒共用，全部错题历史另走错题本接口。

`POST /api/review/complete` 提交 `review_task_id`、本次作答与幂等键；服务端校验任务归属与到期状态，判分并更新级内/累计连对数、级别及下次到期日，响应再给本次答案、上次答案、标准答案和解析供对比。跳过不判错、不计级；连对三次只移出错题本活跃区。进入第 5 级仍保留 30 天到期任务，只有完成该次任务且答对才将复习状态置为已掌握并停止提醒。

### POST /api/agent/chat/langgraph/resume — 教师审批恢复

`POST /api/agent/chat/langgraph/resume` 仅接受当前登录教师对挂起动作的 `decision=approve|reject` 与原审批卡的 `action_id`；服务端复核身份、挂起动作、工具、目标及参数后，批准时才重放一次被拦调用。请求审批或展示审批卡不产生批准状态，拒绝或不匹配不得执行写操作。

### POST /api/question/generate — AI 出题

**请求体**包含：`knowledge_points`（知识点字符串数组如["氧化还原反应", "电化学"]）、`difficulty`（难度如"medium"）、`count`（整数3）、`question_type`（题型如"选择题"）、`teacher_id`（教师ID）。

**成功响应**包含：`success`（true）、`questions`（题目数组）、`generated_count`（已生成数量）、`total_available`（题库总可用量）。每道题目包含 question_id、content（题文）、options（选项数组）、answer（正确答案）、analysis（解析）、knowledge_points（知识点标签）、difficulty（难度）、audit_status（审核状态 passed/warning/blocked 之一）、audit_report（审核报告含四个维度的 status 和 overall_status）。

审核维度为：(1) 系数配平、(2) 反应条件、(3) 产物正确性、(4) 分子结构。阻断规则：任一维度 blocked 则题目标记为"不可用"。

### POST /api/ocr/tasks/batch — 批量答题卡上传

**请求**为 multipart/form-data 格式，包含：`files[]`（文件数组，支持 JPG/JPEG、PNG、PDF、HEIC；前三类是功能清单的必支持格式）、`class_id`（班级ID）、`exam_name`（考试名称如"高一期末模拟考"）。服务端逐个校验实际文件类型、大小及 PDF 页数；PDF 按页建立识别任务。教师身份从访问令牌取得并校验其任教班级，不能仅凭请求体中的 `teacher_id` 授权；旧客户端若仍传 `images` 或 `teacher_id`，只作兼容输入，须按同一规则校验。

**成功响应**包含：`success`（true）、`batch_id`（批次唯一标识）、`total`（总文件数）、`tasks`（任务数组，每项含 task_id、文件名、PDF 页码〔如适用〕、student_name、status）。

处理流程：OCR 识别答案 → 与标准答案对比 → 计算得分 → 统计班级错题分布。

### POST /api/grading/run — 触发 LLM 批改

**请求体**包含：`exam_id`（考试ID如"exam_abc"）、`class_id`（班级ID）。**成功响应**包含：`success`（true）、`grading_job_id`（批改任务标识）、`total_submissions`（总提交数）、`status`（处理状态如"processing"）。

### GET /api/diagnosis/barrier/{class_id}/{exam_id} — 班级障碍诊断

**响应**包含：`success`（true）、`class_id`、`exam_id`、`class_summary`（含 `concept_rate` / `calculation_rate` / `reading_rate` / `forgetting_rate` 四类错因占比和 `top_weak_kps`）、`students`（每项含 student_id、student_name、四类之一或待复核的 `barrier_type`、confidence、weak_kps、recommended_intervention、诊断依据与草稿/已发布状态）。该接口仅允许任教教师按班级和考试读取，未发布草稿不进入学生或家长响应。

**考后诊断与报告发布契约**：教师复核批改结果并保存学生作答成功后，服务端自动将本次错题加入后台诊断队列，分批执行规则初判与模型深析，生成仅教师可见的学生版报告草稿。`GET /api/diagnosis/reports/{report_id}` 供授权教师查看逐题依据和置信度；`PATCH /api/diagnosis/reports/{report_id}` 保存教师修正与理由并追加版本；`POST /api/diagnosis/reports/{report_id}/reanalyze` 只对低置信度或失败记录重新发起模型深析。教师确认后调用 `POST /api/diagnosis/reports/{report_id}/publish`，写入 `status=published`、`confirmed_by`、`published_at`；学生通过本人学习报告接口只读取已发布版本的四类错因、薄弱知识点和学习建议。重复发布须幂等；跨班教师、其他学生和未绑定家长均不得读取。

### POST /api/practice/assign — 自适应练习布置

**请求体**包含：`student_id`（学生ID）、`question_count`（整数10）、`target_barrier`（目标障碍类型如"reading"）、`knowledge_points`（知识点数组如["盐类水解"]）。**响应**包含：`success`（true）、`practice_session_id`（练习会话标识）、`questions`（题目数组）、`estimated_time_minutes`（预估完成时间分钟数）。

### POST /api/report/send-to-students/{exam_record_id} — 一键发送报告

**响应**包含：`success`（true）、`sent_count`（已发送数量）、`failed_count`（失败数量）、`parent_notifications_sent`（家长通知已发送数量）。仅可发送教师已确认发布的报告；草稿或待复核记录不得借此接口对学生可见。家长通知仅针对已绑定家长，按 22 号权限过滤。

---

## 四、SSE 事件协议

Agent SSE 流式输出的首版 11 个事件类型定义；`plan_summary`、`plan_progress` 为规划能力的预留事件：

| event | data payload | 说明 |
|-------|-------------|------|
| `phase` | phase：thinking / executing / reply / awaiting_approval；planning 预留 | Agent 状态切换；`awaiting_approval` 仅更新状态 |
| `text` | content 字符串 | LLM 流式文本输出 |
| `tool_call` | name 工具名、完整 args 参数对象、call_id | 工具调用开始；不另发 `tool_args` |
| `tool_result` | call_id、name、success 布尔、result 或 error | 工具调用结束 |
| `component` | component 组件名、params 参数 | 内联面板渲染指令 |
| `navigate` | page 目标页、params 参数、可选 populate 与 actions | 页面跳转、预填与后续动作；不另发 `populate` 或 `action` |
| `approval_request` | action_id、thread_id、tool、target、parameters_summary、message | 创建教师审批卡，展示将执行的目标与参数 |
| `context` | used_tokens、usage_percent | 上下文占用指示器数据 |
| `exam_images` | q_index 题目索引、urls 图片列表 | 真题图片推送 |
| `error` | message、recoverable、可选 code | 异常信息 |
| `done` | thread_id、tool_calls 汇总、可选 usage | 对话结束 |

前端通过 fetch + ReadableStream 流式读取 SSE 响应，按事件类型分发渲染：`text` 追加聊天内容，`tool_call` 显示工具卡，`component` 内联渲染面板，`navigate` 跳页并处理可选预填与动作，`approval_request` 创建审批卡，`done` 关闭流。审批卡确认或取消调用 `/api/agent/chat/langgraph/resume` 并回传原 `action_id`；传输结束标记 `[DONE]` 不属于业务事件。

---

## 五、认证体系

### JWT 流程

1. `POST /api/auth/login` → 签发 access_token (24h) + refresh_token (7d)
2. 所有 API 请求携带: `Authorization: Bearer {access_token}`
3. access_token 过期 → `POST /api/auth/refresh` → 签发新 access_token

### 认证实现

认证基于 JWT Bearer Token（HS256），access_token 有效期 24 小时，refresh_token 有效期 7 天。JWT 的签发、验签与声明解析使用 `python-jose`，不自行手写 JWT。认证中间件将登录及必要的公开入口列入明确白名单，其余业务 API 默认校验签名、有效期、账号状态和角色，再按资源归属限制数据范围；refresh_token 仅用于换取新访问令牌，不能直接访问业务 API。白名单路径和角色权限详见 [22-权限分级与访问控制系统设计](./22-权限分级与访问控制系统设计.md)。

### 角色权限矩阵

| API 域 | admin | teacher | student | parent |
|--------|-------|---------|---------|--------|
| Auth | R/W | R/W | R/W | R/W |
| School/Grade | R/W | R | - | - |
| Class | R/W | R/W | R | - |
| Exam | R | R/W | R | - |
| Question | R | R/W | - | - |
| OCR | R | R/W | - | - |
| Grading | R | R/W | - | - |
| Diagnosis | R | R/W | R(自身) | - |
| Practice | R | R/W | R/W | - |
| Report | R | R/W | R(自身) | R(子女) |
| Panel | R | R/W | - | - |
| Parent | - | - | R | R/W |
| Notification | R | R/W | R | R |
| Warning | R | R/W | - | - |

图例: R = Read, W = Write, - = 不可访问

---

## 六、分页/排序/筛选

### 通用查询参数

`GET /api/exam/list?limit=20&offset=0&sort_by=exam_date&order=desc`

| 参数 | 类型 | 
|------|------|--------|------|
| `limit` | int | 20 | 每页数量 (最大 100) |
| `offset` | int | 0 | 偏移量 |
| `sort_by` | string | created_at | 排序字段 |
| `order` | string | desc | asc / desc |
| `keyword` | string | - | 关键词搜索 |
| `status` | string | - | 状态过滤 |
| `from_date` | date | - | 开始日期 |
| `to_date` | date | - | 结束日期 |

### 筛选示例

- 搜索全国卷2024年的中等难度题目: `GET /api/question/historical?source=全国卷&year=2024&difficulty=medium`
- 获取某班级最近考试记录: `GET /api/exam/list?class_id=class_abc&sort_by=exam_date&order=desc`
- 获取教师通知（分页）: `GET /api/parent/notifications?parent_id=p_abc&limit=20&offset=0`

---

## 七、错误码体系

### 标准错误响应格式

包含三个字段：`detail`（具体错误描述如"请检查 student_id 是否正确"）、`error_code`（标准错误码如"RESOURCE_NOT_FOUND"）、`suggestion`（修复建议文本）。当前版本以 `detail` 单字段返回实际错误，`error_code` 与 `suggestion` 作为错误码体系预留，随版本逐步启用。

### 错误码定义

| 错误码 | HTTP 状态码 | 说明 |
|--------|------------|------|
| `VALIDATION_ERROR` | 422 | Pydantic 请求体验证失败 |
| `AUTHENTICATION_REQUIRED` | 401 | 未携带有效 token |
| `TOKEN_EXPIRED` | 401 | Token 已过期, 请刷新 |
| `PERMISSION_DENIED` | 403 | 无此资源访问权限 |
| `RESOURCE_NOT_FOUND` | 404 | 请求的资源不存在 |
| `DUPLICATE_RESOURCE` | 400 | 重复创建 (如重复绑定) |
| `BUSINESS_RULE_VIOLATION` | 400 | 业务规则冲突 (如绑定码错误) |
| `INTERNAL_ERROR` | 500 | 服务器内部错误 |
| `LLM_SERVICE_UNAVAILABLE` | 503 | LLM 服务暂时不可用 |
| `OCR_SERVICE_UNAVAILABLE` | 503 | OCR 服务暂时不可用 |

### 业务错误示例

绑定学生失败返回："detail: 绑定码错误", "error_code: BUSINESS_RULE_VIOLATION", "suggestion: 请确认绑定码与学生端显示的一致"。解除绑定失败返回："detail: 绑定关系不存在", "error_code: RESOURCE_NOT_FOUND", "suggestion: 该绑定可能已经解除或不存在"。

---

## 八、速率限制

- 默认限制：每 IP 每分钟 60 次请求，超出返回 HTTP 429 + Retry-After header
- 响应头：X-RateLimit-Limit（限制上限）、X-RateLimit-Remaining（剩余次数）、X-RateLimit-Reset（重置时间戳）
- 关键端点差异化限制：
  - POST /api/question/generate — 10 次/min
  - POST /api/diagnosis/run-llm — 30 次/min
  - POST /api/ocr/tasks/batch — 20 次/min
- 429 响应格式：`{"error": "rate_limit_exceeded", "message": "请求过于频繁，请稍后重试", "retry_after": 30}`

> 通用 API 限流为设计规范预留；当前版本在 LLM 服务内部实现调用频率限制（30 次/分钟内存限流），通用网关限流随部署形态逐步启用。

---

*API 端点总数: 31 个 Router 模块, 约 250 个端点*
*认证方式: JWT Bearer Token (HS256)*
*API 基础路径: `http://localhost:8000/api/` (开发) / `https://chemai.example.com/api/` (生产)*
*文档: FastAPI 自动生成 Swagger UI (`/docs`) 和 ReDoc (`/redoc`)*
