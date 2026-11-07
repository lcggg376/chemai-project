# ChemAI 后端

FastAPI 后端，使用 Python 3.12、SQLAlchemy 2.x、SQLite 与 Alembic。

在本目录下使用 PowerShell 执行：

```powershell
# 首次安装或重建环境
python -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install -r requirements.txt --index-url https://pypi.org/simple

# 启动开发服务（无需激活虚拟环境）
$env:JWT_SECRET_KEY = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

接口：`GET http://127.0.0.1:8000/`

返回：

```json
{"message": "ChemAI API is running"}
```

交互式 API 文档：<http://127.0.0.1:8000/docs>。

## 数据库初始化与迁移

在 `chemai-backend` 目录运行；使用项目虚拟环境，避免系统 Anaconda Python：

```powershell
.\.venv\Scripts\python.exe -m pip --isolated install -r requirements-dev.txt --index-url https://pypi.org/simple
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q
```

默认数据库为 `chemai-backend/data/chemai.db`，与启动目录无关，可用环境变量 `DATABASE_URL` 覆盖，例如 `sqlite:///G:/data/chemai.db`。相对数据库路径相对于后端目录解析。应用启动不会自动创建表，不写入演示账号。每次连接启用外键、WAL 和 5 秒锁等待；显式事务保证失败时回滚，包括初始迁移遇到旧表冲突时。已有数据库先备份，不能用初始迁移覆盖未知旧结构。

修改模型后，先生成并审查迁移，再升级：

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m 'describe model change'
.\.venv\Scripts\python.exe -m alembic upgrade head
```

`downgrade base` 会删除业务表，只用于一次性测试库。实际回退应停止服务并恢复迁移前备份。本轮只有初始迁移 `0001`。

## 模型关系与边界

所有 ORM 模型定义在 `app/models.py`，共 18 个模型／表：

| 业务 | 模型 |
|---|---|
| 组织及身份 | School、Grade、Class、Teacher、TeacherClassSubject、Student、Account |
| 家长 | Parent、StudentParentBinding |
| 题库及试卷 | ExamBank、Question、ExamPaper、ExamPaperQuestion |
| 考试与诊断 | ExamRecord、StudentAnswer、Diagnosis |
| 错题与复习 | WrongBook、ReviewPlan |

- 学校→年级→班级；学生关联学校与班级，教师通过任课关系关联多个班级。复合外键阻止跨校组织、题库、试卷和错题关联。
- 题库包含题目，题目支持 choice/fill_blank/calculation/experiment；知识点为字符串标签数组。试卷通过 ExamPaperQuestion 复用题目并保存独立题干、答案、解析快照和满分。
- ExamRecord 是某学生的一次考试，student+paper+attempt_number 唯一，可多次考试。每次的逐题作答唯一，total_score 从本次作答得分求和，未作答题不会伪造作答或分数。
- Diagnosis 归属于学生，可关联该学生某次考试，存薄弱知识点和建议。WrongBook 是学生与题目的唯一错题条目，可指向原错误作答；ReviewPlan 是该错题的唯一间隔复习计划，保存 0–5 级与复习历史。5 级状态为 done 且不再有下次时间。
- 账户只允许 teacher/student/parent，并且恰好引用一个同角色档案；密码仅在 Account.password_hash 存储，Parent 不重复保存凭据。教师审核状态 pending/approved/rejected 与账户 active/disabled 分开建模。JWT 登录和对象权限已接入；公开注册、绑定码兑换、自动诊断和复习调度尚未实现。
- 学生仅存化名和校内学号，不采集真实姓名或身份证号。可选绑定码为 6 位数字，模型不自动发码或授予权限。
- 基础外键、唯一性、枚举、非负值与复习状态由数据库检查。跨记录的作答满分、诊断归属、错题作答来源由 ORM flush 校验；Core／批量 SQL 绕过这些 ORM 校验，不能作为业务写入入口。
- 被历史或账户引用的记录使用 RESTRICT，不级联删除学习数据。学生转班、跨校迁移等历史变更未实现，需后续定义专门流程。

## JSON 字段契约

`app/json_schemas.py` 使用 Pydantic 校验写入，拒绝未知键和非法取值。33 号文档提供的是业务结构说明，以下字段名为本次落地契约：

| 字段 | 结构 |
|---|---|
| Student.barrier_profile / Diagnosis.barrier_profile | concept/reading/expression 三个 0–1 占比，总和为 1；未诊断时为 null |
| Question.options | 选择题为四个 `{label: A/B/C/D, text}`，非选择题为 null |
| Question.knowledge_points | 字符串数组 |
| Question.audit_report | coefficient/condition/product/structure 各含 status/detail，另含 overall、duration_ms |
| ExamPaper.question_stats | questions[] 含 question_number/error_count/error_rate/knowledge_points/common_errors，high_error_knowledge_points[] 含 name/error_rate，average_score |
| ExamPaperQuestion.snapshot | content/question_type/options/answer/analysis/knowledge_points |
| Diagnosis.weak_knowledge_points / suggestions | `[{name, error_rate}]` / 字符串数组 |
| ReviewPlan.history | `[{level, reviewed_at, is_correct}]` |
| Student.current_plan | title/created_at/daily_tasks[]，每天含 day/topic/exercise_count |

时间必须带时区，数据库统一存 UTC，读取恢复 UTC 时区。枚举采用 33 号文档的代码：考试 monthly/practice/homework，来源 ai/manual/daily_practice/ocr；其余难度、审核、障碍枚举也在 models.py 中声明并生成 SQLite CHECK。

**修改 JSON 时重新赋值整个字段**，例如 `question.knowledge_points = [*question.knowledge_points, '盐类水解']`。不要对已加载 JSON 的嵌套 dict/list 原地修改，SQLAlchemy 不会自动追踪这种更改。复习数组等默认值使用工厂函数，避免共享对象。

## 用户认证与权限

认证逻辑位于 `app/auth.py`，ASGI 中间件位于 `app/middleware/auth.py`。JWT 由 **python-jose** 签发与验证，固定 HS256、必需 sub/iat/exp、默认 30 分钟有效期；`ACCESS_TOKEN_EXPIRE_MINUTES` 可设为 1–10080 的整数。启动时要求 `JWT_SECRET_KEY` 至少 32 字节，缺失或无效则启动失败。上方随机生成命令不把密钥写入仓库；若希望重启后已有令牌继续有效，应在部署环境中持久配置同一随机密钥。`.env.example` 仅为配置参考，程序读取进程环境，不自动加载 `.env`。

密码用 Argon2 哈希，创建密码要求 12–128 个字符。用户名去首尾空白、不区分大小写，密码保留空白。未知账号、错误密码、已停用账号或未批准教师均返回相同 401；每个保护请求重新读取当前账号和角色，不信任令牌中的角色声明。

| 角色 | 权限 |
|---|---|
| teacher | 管理自己的题库；管理本人创建且当前任教班级内的考试；读取任教班级名单及学生报告 |
| student | 具备作答权限，仅能读取自己的报告；作答业务接入时须检查本人考试记录 |
| parent | 仅能读取 active 绑定子女报告，支持跨校多子女；不能看班级名单、题库、考试管理或其他学生 |

所有路径默认需要 Bearer token。公开白名单精确匹配方法与路径：`GET /`、`POST /api/auth/login` 和开发文档页面；不会豁免整个 `/api/auth/`。当前没有 WebSocket 业务，中间件拒绝 WebSocket 连接。无效或缺失登录返回 401、角色不允许返回 403、对象不存在或不在权限范围返回 404。角色、学校、任课关系、亲子绑定均以服务端数据库为准；解绑、删除任课关系、停用账户或拒绝教师后，下一个请求立即生效。

已接入的 API：

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/api/auth/login` | 表单 username/password 登录，返回 access_token/token_type/expires_in |
| GET | `/api/auth/me` | 当前账户与角色，响应不含凭据 |
| GET | `/api/classes/{class_id}/students` | 任教班级学生名单 |
| GET / POST | `/api/exam-banks` | 本人题库列表／创建 |
| GET / PUT / DELETE | `/api/exam-banks/{bank_id}` | 本人题库详情／基础信息更新／删除 |
| GET / POST | `/api/exams` | 本人且任教班级内的考试列表／创建 |
| GET / PUT / DELETE | `/api/exams/{paper_id}` | 授权考试详情／名称和类型更新／删除 |
| GET | `/api/students/{student_id}/learning-summary` | 按角色限制的学生成绩、诊断与复习摘要 |

列表支持 offset>=0、limit=1–100，默认 0/20；统计数量只计授权范围。删除被题目或学习历史引用的资源返回 409，考试不能通过更新转移班级。本轮管理接口仅覆盖基础信息，不包含编辑试题、组卷、作答提交或批改流水线。

后续作答接口使用 `Depends(require_permission(Permission.ANSWER_SUBMIT))`，并调用 `own_attempt(session, principal, record_id)` 验证当前学生对考试记录的所有权，不能信任客户端提交的 student_id 或分数。`teaching_classes`、`visible_students`、`owned_banks`、`managed_exams` 为其他业务接口提供同一范围规则。

## 本地初始化账号

先运行数据库迁移，再运行下列命令。每个命令输出实际 ID；将示例中的 1 替换为对应输出 ID，避免假设已有库的自增值。

```powershell
.\.venv\Scripts\python.exe -m app.cli school --name '示例学校'
.\.venv\Scripts\python.exe -m app.cli grade --school-id 1 --name '高一' --year 2026
.\.venv\Scripts\python.exe -m app.cli class --grade-id 1 --name '一班'
.\.venv\Scripts\python.exe -m app.cli account --role teacher --username teacher1 --display-name '教师甲' --school-id 1
.\.venv\Scripts\python.exe -m app.cli account --role student --username student1 --display-name '学生化名' --class-id 1 --student-number '001'
.\.venv\Scripts\python.exe -m app.cli account --role parent --username parent1 --display-name '家长甲'
.\.venv\Scripts\python.exe -m app.cli teach --teacher-id 1 --class-id 1
.\.venv\Scripts\python.exe -m app.cli bind --parent-id 1 --student-id 1 --relation mother
```

账号创建会隐藏输入并二次确认密码，命令参数不接受明文密码。教师由持有数据库写权限的本地操作人员创建为 approved，亲子绑定由本地操作人员核实后创建为 active；没有公开注册、默认账号或 HTTP 自助提升角色的入口。重复创建报冲突并回滚，不覆盖旧数据。可用 `disable/enable --account-id`、`unteach --teacher-id --class-id`、`unbind/activate-binding --binding-id` 明确变更权限。`python -m app.cli --help` 查看命令。

登录与读取示例（密码通过隐藏交互读取）：

```powershell
$credential = Get-Credential -UserName 'student1' -Message '输入 ChemAI 账号密码'
$login = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/auth/login' -Body @{username=$credential.UserName;password=$credential.GetNetworkCredential().Password}
$headers = @{Authorization="Bearer $($login.access_token)"}
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/auth/me' -Headers $headers
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/students/1/learning-summary' -Headers $headers
```

不记录请求密码、完整令牌或 Authorization 头；验证错误响应移除输入值。报告响应采用字段白名单，不输出学号、原始作答、标准答案、班级统计或其他学生信息。当前仅 access token，无刷新或服务端注销黑名单；客户端删除令牌退出，停用账号可立即撤销访问。
