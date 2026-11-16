# ChemAI 后端

FastAPI 后端，使用 Python 3.12、SQLAlchemy 2.x、SQLite 与 Alembic。

生产容器部署见[单镜像部署说明](../deploy/README.md)，包含环境变量模板、前后端镜像、数据卷、启动迁移和升级前备份步骤。

教师出题工作台已实现，入口 `/workbench`。从根目录执行 `./start-workbench.ps1` 可构建并启动（默认 8001 端口）。完整启动、AI 服务配置、API 行为及审核边界见 `../chemai-frontend/README.md`。工作台 API 位于 `/api/workbench`，沿用本节描述的教师 JWT 和题库归属权限。

教师基础聊天入口为 `/teacher/chat`，API 为 `/api/teacher/chat`，支持化学及日常问答、连续追问、本人持久会话、停止与失败重试。聊天不调用题库、学情、OCR或发布工具；配置、接口及0015迁移/回滚说明见[教师聊天说明](docs/teacher-chat.md)。

OCR 公式证据恢复、结构图/表格关联及独立插图的操作与升级说明见[化学 OCR 图文核对](docs/ocr-content-fidelity.md)；历史批次删除/撤销、实时框选和公式编辑见[工作台使用说明](docs/ocr-workbench-usability.md)。真实 AI 出题偶发空正文的排查与验证见[出题故障记录](docs/authoring-generation-fix.md)。这些本地验收记录不代表已完成线上部署。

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

确定性发布检查还包括业务 API 认证覆盖、弃用警告检查、前端测试与构建，以及逐测试 ID 基线比较；从项目根目录运行的完整命令见[系统回归与 CI](docs/system-testing.md)。题目契约、审核、学生历史授权回查和 SSE 游标校验的当前路径见[共享模块边界](docs/module-boundaries.md)。

默认数据库为 `chemai-backend/data/chemai.db`，与启动目录无关，可用环境变量 `DATABASE_URL` 覆盖，例如 `sqlite:///G:/data/chemai.db`。相对数据库路径相对于后端目录解析。应用启动不会自动创建表，不写入演示账号。每次连接启用外键、WAL 和 5 秒锁等待；显式事务保证失败时回滚，包括初始迁移遇到旧表冲突时。已有数据库先备份，不能用初始迁移覆盖未知旧结构。

修改模型后，先生成并审查迁移，再升级：

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m 'describe model change'
.\.venv\Scripts\python.exe -m alembic upgrade head
```

`downgrade base` 会删除业务表，只用于一次性测试库。实际回退应停止服务并恢复迁移前备份。当前 head 为 `0017`，原始 `0001` 保持不变；`0015` 新增教师聊天独立表，`0016` 新增 OCR 派生文档，`0017` 新增题目图文与独立插图。已有相应内容时拒绝有损降级，升级前须备份数据库及私有文件。

`0002` 为 students、exam_papers、exam_paper_questions 的六项唯一约束区分名称，解决 Alembic 对重名约束的比较不稳定；不改变唯一性列集合或题目业务字段。SQLite 迁移在专用连接中事务化重建三张表并恢复索引，提交前执行全库外键检查；应用连接仍默认开启外键。升级/回退和故障回滚由 `tests/test_migration_0002.py` 使用完整学习引用链验证。该迁移需要在线连接，不支持离线 SQL 生成。

**已有数据库升级前先停止应用并备份**。使用 SQLite 在线备份 API 或 SQLite `.backup` 取得一致备份，不能在 WAL 仍有写入时仅复制主 `.db` 文件。备份后执行 `python -m alembic upgrade head`，再执行 `python -m alembic check`。根目录启动脚本也会执行升级，应在运行脚本前完成备份。本轮只在一次性验收库执行该迁移，未自动升级正常业务库。回退至 `0001` 会恢复原约束名称并保留数据，但也恢复原重名问题；正式环境仍优先用升级前备份回退。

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
| Question.visual_content | 默认空 `blocks`；独立插图引用及可选表格文字，不含私有文件路径 |
| Question.audit_report | coefficient/condition/product/structure 各含 status/detail，另含 overall、duration_ms |
| ExamPaper.question_stats | questions[] 含 question_number/error_count/error_rate/knowledge_points/common_errors，high_error_knowledge_points[] 含 name/error_rate，average_score |
| ExamPaperQuestion.snapshot | content/question_type/options/answer/analysis/knowledge_points；新快照可含 visual_content，旧快照保持兼容 |
| Diagnosis.weak_knowledge_points / suggestions | `[{name, error_rate}]` / 字符串数组 |
| ReviewPlan.history | `[{level, reviewed_at, is_correct}]` |
| Student.current_plan | title/created_at/daily_tasks[]，每天含 day/topic/exercise_count |

时间必须带时区，数据库统一存 UTC，读取恢复 UTC 时区。枚举采用 33 号文档的代码：考试 monthly/practice/homework，来源 ai/manual/daily_practice/ocr；其余难度、审核、障碍枚举也在 models.py 中声明并生成 SQLite CHECK。

**修改 JSON 时重新赋值整个字段**，例如 `question.knowledge_points = [*question.knowledge_points, '盐类水解']`。不要对已加载 JSON 的嵌套 dict/list 原地修改，SQLAlchemy 不会自动追踪这种更改。复习数组等默认值使用工厂函数，避免共享对象。

## 用户认证与权限

认证逻辑位于 `app/auth.py`，ASGI 中间件位于 `app/middleware/auth.py`。JWT 由 **python-jose** 签发与验证，固定 HS256、必需 sub/iat/exp、默认 30 分钟有效期；`ACCESS_TOKEN_EXPIRE_MINUTES` 可设为 1–10080 的整数。启动时要求 `JWT_SECRET_KEY` 至少 32 字节，缺失或无效则启动失败。上方随机生成命令不把密钥写入仓库；若希望重启后已有令牌继续有效，应在部署环境中持久配置同一随机密钥。可编辑被 Git 忽略的 `chemai-backend/.env` 配置模型密钥，根目录 `start-workbench.ps1` 会按字面值导入配置且保留已有非空环境变量，不打印值。直接运行默认应用的 uvicorn 也会读取后端 `.env`，已有非空进程环境变量优先。`.env.example` 提供无真实密钥的模板。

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

列表支持 offset>=0、limit=1–100，默认 0/20；统计数量只计授权范围。题目实体及考试等资源受业务引用保护，不能删除时返回 409；题库文件夹删除现在保留题目（详见下节）。考试不能通过更新转移班级，完整组卷、作答提交或批改流水线尚未实现。

## 题库管理 API 与兼容迁移

前端 `/exam-banks` 沿用教师登录。主 API 为 `/api/banks`，旧 `/api/exam-banks` 指向同一处理逻辑，保留主要字段和路径。

| 方法 | 路径 | 行为 |
|---|---|---|
| GET / POST | `/api/banks` | 本人题库分页列表/创建；列表支持 q、region、year，scope=shared 为收到的有效只读分享 |
| GET / PUT / DELETE | `/api/banks/{id}` | 详情/更新/删除文件夹及成员，删除保留题目；预设题库删除 409 |
| GET / POST | `/api/banks/{id}/questions` | 分页筛选题目/批量加入已有题目，body 为 question_ids 数组（1–100） |
| POST | `/api/banks/{id}/questions/remove` | 批量解除关联，保留题目及其他文件夹关联 |
| DELETE | `/api/banks/{id}/questions/{qid}` | 单题解除关联 |
| PUT | `/api/banks/{id}/questions/{qid}/position` | position 为零基全局位置，expected_version 为成员列表返回的 order_version；冲突 409 |
| GET | `/api/banks/{id}/share-candidates` | 同校共同任教年级的有效教师候选，仅创建者可查 |
| GET / POST | `/api/banks/{id}/shares` | 授权列表/只读分享，POST body 为 teacher_id；重复授权幂等 |
| DELETE | `/api/banks/{id}/shares/{teacher_id}` | 创建者撤销只读分享，重复撤销幂等 |

成员列表支持 q、question_type、difficulty、source、offset、limit，按持久顺序展示；全部题目和未分类仍按创建时间/标识倒序。`/api/workbench/questions` 增加 question_type、bank_id、unclassified，后两者互斥。批量操作整批校验及提交，无效/越权对象 404；参数无效 422，数据库竞争或保护冲突 409。删除未被业务引用的题目实体会同时清理全部成员；业务引用冲突时全部回滚。

共享接收者只允许在授权题库详情/成员接口读取，写入和个人工作台访问原题仍返回 404。候选、授权和每次共享读取均按 `TeacherClassSubject → Class.grade_id` 复核共同年级，且双方账号有效、教师审核通过、同校；不会按年级名称跨学校匹配。题目所有权保持原教师，不允许把共享题目关联到接收者的题库。

迁移 `0003` 新增题目独立 teacher_id、多对多成员、分享及顺序字段，从旧 bank_id 回填所有权和初始成员，保留原题标识、字段和引用。**兼容性变化**：题目 bank_id 可为 null，不能再靠连接这个字段判断所有者；非空题库删除由原 409 变为删除文件夹并保留题目。前后端应同时升级。

部署前停服务并对 SQLite 数据及 WAL 取得一致备份，再运行既有启动脚本（其中包含 `alembic upgrade head`），或按本文迁移命令单独升级。`0001`、`0002` 未修改，本次开发只迁移一次性测试库。新状态无法由旧单一归属模型无损表示时，降级会在任何改表前拒绝；多文件夹、未分类、有效分享、人工排序或新元数据应使用升级前备份恢复旧应用，不能静默丢弃关系。

`tests/test_banks.py` 与 `tests/test_migration_0003.py` 覆盖题库、排序、分享、权限、事务和带数据兼容迁移；本次逐场景证据在 `openspec/changes/add-question-bank-management/verification.md`。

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


## 学生障碍诊断

新增 `/diagnosis` 页面及 `/api/diagnosis` 接口、22条YAML迷思规则、四类融合、考试完成自动任务和知识热力图。使用、API、隔离演示及0004迁移边界见 [诊断说明](docs/diagnosis.md)。本期接入已有完整判分记录，未实现完整考试作答/批改页面。

## 自适应练习

新增学生 `/practice`、教师 `/practice/manage` 和 `/api/practice`，核心逻辑为 `app/services/adaptive_practice.py`。支持ZPD、障碍策略、AI生成与审核、四类题作答、AI建议与教师复核、掌握模型及错题回写。使用与接口、独立演示和0005迁移/回滚见 [练习说明](docs/adaptive-practice.md)。正常业务库未在开发验收中自动升级。


间隔复习与错题强化入口为 `/review`、`/wrong`，需迁移至0006；规则、接口、停服备份与隔离验收见 [spaced-review.md](docs/spaced-review.md)。

教师学情面板入口为 `/dashboard`，汇总API为 `/api/dashboard/`，预警中心为 `/warnings`。支持知识点得分率热力图、最近5场考试平均分、连续两场低于60%高亮及四类预警日检和处理闭环；需显式迁移至0007。统计口径、接口、部署和隔离演示见 [dashboard.md](docs/dashboard.md)。

答题卡批改入口为 `/ocr-grading`（兼容 `/ocr`、`/ocr/grading`），核心为 `app/services/ocr_pipeline.py`，API为 `/api/ocr`。支持MinerU＋百度双引擎、四题型建议、教师逐题复核后正式入库、试卷导入题库和专用Agent确认卡；需显式迁移至0008。`.env`配置、私有存储、操作和隔离演示见 [OCR说明](docs/ocr-grading.md)。

学生入口为 `/student/login`，六个业务页面统一在 `/student/`：首页、我的考试、练习、错题复习、学情报告、个人设置。四栏导航为首页／练习／错题／我的；AI助教与七日计划作为二级入口。新增本人正式证据报告、冻结考试详情、持久流式助教、私有照片核对、个人计划、改密撤销旧令牌及已有家长授权闭环。需迁移至0009；正常业务库未在开发验收中升级。配置、口径、接口和迁移回滚说明见 [学生端说明](docs/student-portal.md)。


## 家长端与站内通知

家长端 `/parent/`、学生消息 `/student/messages`、教师公告 `/notifications` 已接入。支持学校账号及有效邀请码注册、三 Tab、多子女、正式学情、平台活跃计时、版本周报、私有流式助教和站内通知。需停服备份后显式迁移至 0010；正常业务库未在开发验收中升级。使用、API、隔离演示、重试和回滚见 [家长端说明](docs/parent-portal.md)。
