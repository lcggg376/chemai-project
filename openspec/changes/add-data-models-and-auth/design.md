## Context

已阅读项目内 `4.产品设计/33-数据模型设计.md`，用户给出的 `../4.产品设计/` 从项目根目录解析不存在，从后端目录解析则对应该文档。文档实际描述完整产品 24 个实体／26 张表，并非 17 个；本次以用户最新明确列出的六项业务为实现范围，不照搬 OCR、预警、通知及 Agent 记忆模型。

原提案的 17 模型方案由本设计替代。当前实施包含模型与 Alembic，以及用户最新请求的 python-jose 认证、三角色权限和 API 中间件。模型中的绑定关系通过实时对象查询转化为接口权限。

## Goals / Non-Goals

**Goals:**
- 所有 ORM 模型集中在 `chemai-backend/app/models.py`，SQLite 通过 Alembic 版本化迁移。
- 学校关系、三角色账户、题库题目、可复用试卷、多次学生考试、报告、错题与间隔复习形成可追溯链。
- JSON 契约可校验、外键新连接生效、未知旧库冲突事务回滚，根接口保持兼容。

**Non-Goals:**
- 不实现公开注册、教师审批流程、完整出题／组卷／作答批改流水线、诊断算法或复习调度；提供受控本地初始化、基础资源管理和报告摘要。
- 不导入参考文档中全部 26 表，不实现转班和历史学籍重建，不采集学生真实姓名或身份证号。

## Decisions

### 1. 领域与关系

| 业务 | ORM 模型／表 |
|---|---|
| 组织 | School/schools、Grade/grades、Class/classes |
| 用户 | Teacher/teachers、TeacherClassSubject/teacher_class_subject、Student/students、Account/accounts |
| 家校 | Parent/parents、StudentParentBinding/student_parent_bindings |
| 题库 | ExamBank/exam_banks、Question/questions |
| 试卷 | ExamPaper/exam_papers、ExamPaperQuestion/exam_paper_questions |
| 学习记录 | ExamRecord/exam_records、StudentAnswer/student_answers、Diagnosis/diagnoses |
| 复习 | WrongBook/wrong_books、ReviewPlan/review_plans |

共 18 个模型与表。相较旧设计，题库采用用户指定 ExamBank，一道题归属一个题库；试卷与题目通过有序关联复用，关联保存原题快照及满分。ExamRecord 改为一个学生一次考试，student+paper+attempt_number 唯一，同一试卷可重考；逐题作答属于具体考试记录。总分从该次作答求和，避免与明细漂移。

Diagnosis 属于学生，可选关联该学生的一次考试，包含薄弱知识点、建议和障碍画像，不再是一条作答的单个诊断。WrongBook 是学生与题目唯一错题条目，可追溯首次错误作答；ReviewPlan 与错题条目一对一，包含级别、状态、下次时间及复习历史。

学校链、任教、题库、试卷、错题采用含 school_id 的复合外键约束，避免跨校错接；考试记录通过 class_id 复合外键保证学生与试卷同班，作答通过 paper_id 复合外键保证作答题目与考试属于同一试卷。账号通过 CHECK 保证三种角色恰好关联一个正确档案，凭据只保存在 Account；用户名由 ORM strip+casefold 规范化。

选择题必须有 A/B/C/D 四个不同选项，非选择题不设置选项。复习级别 0–5，状态 pending/overdue/done；done 必须为 5 级且 next_review_at 为 null，其他状态级别小于 5 且下次时间非空。参考 28 号设计文档采用 done 表示已掌握。本轮不自动计算间隔或更新状态。

枚举遵照 33 号设计文档的 API 代码：RecordType=monthly/practice/homework、QuestionSource=ai/manual/daily_practice/ocr、Difficulty=easy/medium/hard/competition、AuditStatus=passed/warning/blocked、BarrierType=concept/reading/expression；新增题型 choice/fill_blank/calculation/experiment，以及账号、教师审核、亲子绑定与复习状态枚举。Teacher 保留 pending/approved/rejected 审核状态，但不新增第四种账号角色。

### 2. 存储与 JSON

采用同步 SQLAlchemy 2.0.57、Alembic 1.20.1，与项目 Python 3.12 及现有 FastAPI 一起通过 pip check 验证。`app/database.py` 定义 Base、UTC 时间类型、数据库工厂与请求级事务依赖。默认库为后端绝对路径 data/chemai.db；相对 DATABASE_URL 相对于后端目录解析。所有连接启用外键、WAL、busy_timeout=5000；显式 BEGIN 使 Python 3.12 的 SQLite DDL 支持失败回滚。

主要模型记录 UTC 创建及更新时间；输入 datetime 必须带时区，存储去偏移的 UTC，读取恢复 UTC。分数使用 Numeric(8,2)，total_score 从明细以 Decimal 求和。保留有历史引用实体使用 RESTRICT，不配置 ORM 删除级联。

33 号文档第九节是业务结构说明，并没有逐字段机器可读 Schema；本次在 app/json_schemas.py 落地 Pydantic 契约：障碍画像三个占比之和为 1，错题统计含逐题错误、薄弱点排行和均分，复习历史含 level/reviewed_at/is_correct，审核报告含四维与 overall/duration_ms，学习计划含 title/created_at/daily_tasks。补充题目选项、知识点列表、报告薄弱点／建议及试卷快照结构。均拒绝未知键，使用 SQLAlchemy JSON 类型保存，写入时验证。

JSON 必须替换整个字段来修改；已加载对象的嵌套原地修改不会自动持久化，这与 SQLAlchemy JSON 行为一致，不声称支持深层可变追踪。未生成的画像／报告为 null，列表默认值使用函数工厂。

SQLite 的跨行 CHECK 不适用于关联满分、诊断归属与错题来源校验，采用 Session.before_flush 验证，包含直接外键编辑和已加载关系场景。Core／批量 SQL 会绕过 ORM 校验，不支持作为业务写入入口；基础关系及学校隔离仍由数据库复合外键保障。后续接口需在此基础上增加访问者授权。

### 3. 迁移与验证

Alembic 初始版本 0001 使用冻结的 op.create_table／索引／约束语句，不导入活动模型执行 create_all；自定义 Python JSON/UTC 类型在迁移中渲染为标准 JSON/DateTime，避免未来模型改动改变旧迁移。自动生成仅用于草拟，已验证升级、降级再升级、alembic check 无结构差异、外键检查通过。应用不自动建表或创建账号。

测试使用临时文件 SQLite 并运行真实迁移，覆盖组织到报告／错题／复习完整链、重复考试、跨校跨班关联、选项和 JSON 校验、分数、身份约束、来源归属及保留历史；另外验证旧 schema 冲突不会覆盖原数据或留下部分新表。依赖和工具命令见后端 README。

技术依据：[SQLAlchemy 声明式模型](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html)、[JSON 类型与变更追踪](https://docs.sqlalchemy.org/en/20/core/type_basics.html#sqlalchemy.types.JSON)、[Alembic 官方教程](https://alembic.sqlalchemy.org/en/latest/tutorial.html)。

### 4. 认证、权限与中间件

按用户指定使用 python-jose[cryptography] 3.5.0，不再使用旧计划中的 PyJWT。认证与权限位于 app/auth.py；中间件位于 app/middleware/auth.py。JWT 只含 sub/iat/exp，由库完成签名及验证，固定允许 HS256，强制必需声明，再检查主体为有效 SQLite 整数 ID、时间为整数且顺序有效、签发时间不在未来。默认 30 分钟，允许 1–10080 分钟；密钥从 JWT_SECRET_KEY 环境变量读取且至少 32 字节，配置在应用生命周期启动时校验，没有随机隐式默认密钥。

密码用 pwdlib[argon2] 生成独立带盐哈希，初始化要求 12–128 字符且隐藏双次输入。未知账号同样执行虚拟哈希验证；不存在、密码错误、停用及未批准教师统一 401。数据库中的当前角色和档案是授权来源；每请求检查账户状态，教师必须 approved。令牌不缓存亲子绑定、任教关系或角色权限。

中间件采用纯 ASGI，每请求的主体仅保存在 scope.state；数据库查身份在线程池执行并及时关闭 Session，不在事件循环中运行同步 ORM。白名单按方法和完整路径匹配，仅根接口、登录及开发文档公开；不豁免整个 auth 前缀，不默认放行未知 API 或 OPTIONS，没有 WebSocket 业务时拒绝连接。缺失／重复／非法 Authorization、无效令牌返回 401 和 Bearer challenge。

角色权限固定为 teacher 的 banks:manage/exams:manage/classes:read/reports:read、student 的 answers:submit/reports:read、parent 的 reports:read。受保护业务通过 require_permission 依赖校验角色，再用 owned_banks、managed_exams、teaching_classes、visible_students 限定对象；学生后续作答接口同时调用 own_attempt 验证本人考试记录，不接受客户端分数作为可信成绩。

真实资源接口包括题库列表／详情／基础信息创建更新删除、考试列表／详情／基础信息创建更新删除、任教班级学生列表、三角色可见学生报告。考试管理仅限本人创建、同校且当前任教班级；不通过更新转移班级。删除被引用资源返回 409。列表先授权过滤再计数／分页，offset>=0、limit=1..100、默认 0/20；详情越权与不存在均为 404，禁止角色为 403。后续组卷、学生作答提交与批改流程不在此建立。

报告字段白名单为 student_id/display_name/scores/diagnoses/reviews：成绩含考试记录 ID、考试名称／类型／次数、得分与试卷满分；诊断含记录标识、weak_knowledge_points、suggestions、barrier_profile；复习含 plan_id/question_id/review_level/status/next_review_at/completed_at。适配当前报告模型，不虚构旧规格中的单题诊断置信度。不返回学号、原始作答、答案、排名、班级统计或关联账户。家长只查询 active 绑定子女，学生仅本人，教师仅任教学生；每次重新查询绑定与任课关系。

本地 app.cli 提供组织、三角色账号、任教关系、绑定及启停命令，不通过 HTTP 注册或授予角色。持有本地数据库写权限的操作人员负责核实身份；其初始化教师为 approved、绑定为 active。创建失败整体回滚，重复创建拒绝覆盖。测试使用临时迁移库运行同样命令和三角色登录，不在正常库写入演示密码。

配置参考见后端 .env.example；读取进程环境，不自动加载 .env。应用错误响应移除验证错误里的输入值，CLI 失败不打印 SQL 参数或哈希，开发文档只公开静态接口结构。无刷新令牌或注销黑名单，停用账户即时阻断，其他访问令牌在配置有效期后过期。验证依据为 [python-jose 上游实现](https://github.com/mpdavis/python-jose/blob/master/jose/jwt.py)。

## Risks / Trade-offs

- [跨行业务校验依赖 ORM] → 统一 ORM flush，后续接口不得以 bulk SQL 绕过；数据库独立保障学校与考试关联。
- [JSON 原地修改未追踪] → 文档明确整体重新赋值并提供测试。
- [SQLite 写锁] → WAL、短事务和等待超时；本次不承诺多实例高吞吐。
- [组织归属在历史链中被复合外键引用] → 当前拒绝简单转班，后续应设计历史学籍迁移流程。
- [绑定码尚无兑换协议] → 模型只提供可选六位码与绑定状态，不作为现成登录或授权能力。

## Migration Plan

1. 安装 requirements-dev.txt，运行 pip check。
2. 检查并备份已有库，配置可选 DATABASE_URL；初始迁移遇未知旧表明确失败并回滚，不覆盖。
3. 在后端目录运行 python -m alembic upgrade head，再运行 current/check 与 pytest；默认生成 data/chemai.db。
4. 回退时停止服务并恢复备份；downgrade base 仅用于一次性测试库，禁止自动删除现有业务数据。
