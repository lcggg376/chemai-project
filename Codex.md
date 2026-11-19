# ChemAI 项目信息

## 版本与系统回归

发布版本以根目录 `VERSION` 为准，前端 npm 清单及锁文件使用对应三段版本；变化记录见 `CHANGELOG.md`。系统回归、CI 和逐测试 ID 基线的命令及边界见 `chemai-backend/docs/system-testing.md`，共享领域模块边界见 `chemai-backend/docs/module-boundaries.md`。这套确定性检查不代表完整七层 AI 评测或真实供应商质量验收；GitHub 分支保护需由管理员另行配置。

## 项目定位

ChemAI 是一个化学自适应学习平台，面向教师、学生和家长。

## 技术栈

- 后端：Python + FastAPI
- 前端：Vue3
- 数据库：SQLite

## 开发方式

通过与 Codex 对话逐步开发，按用户明确指定的任务推进。
项目代码、文档和本地数据均保存在当前工作目录 `G:\AGI\A-ChemAI-mvp` 下。

## 当前项目结构

- `chemai-backend/`：Python 后端，包含 `.venv/` 虚拟环境、FastAPI 入口 `main.py`、`app/models.py` 数据模型、JSON Schema、Alembic 迁移与测试。
- `DESIGN.md`：已有设计规范。
- `PRD-智辅化学-Agent产品需求文档.md`：已有产品需求文档。

## 当前进度

已初始化最小 FastAPI 骨架，根路径返回 `{"message": "ChemAI API is running"}`。
已实现 18 个 SQLAlchemy 模型，覆盖组织、三角色账户档案、题库、试卷、学生多次考试作答、诊断报告、错题与复习、亲子绑定；默认 SQLite 库 `chemai-backend/data/chemai.db` 已迁移至 `0001`。
已实现 python-jose JWT 登录、Argon2 密码哈希、教师／学生／家长角色与对象级权限，认证逻辑位于 `app/auth.py`，默认保护 API 的中间件位于 `app/middleware/auth.py`。
提供本地账号初始化命令、教师题库与考试基础信息管理、任教班级名单及可见学生学情摘要。已新增 Vue3 出题工作台 `/workbench`，支持教师登录、手动题目 CRUD、搜索筛选、出题历史、AI 可编辑草稿及保守的四维规则审核；AI 需配置兼容 Chat Completions 的服务，复杂化学语义仍需人工复核。前端在 `chemai-frontend/`，根目录 `start-workbench.ps1` 默认在 8001 端口构建并启动。完整组卷／作答批改流程尚未实现，学生作答提供权限与本人考试记录守卫供后续接入。
根目录启动脚本现支持读取 `chemai-backend/.env`，可在本机填写 DeepSeek 密钥，文件已被 Git 忽略；已有非空进程环境变量优先，直接运行 uvicorn 也读取后端 .env，非空进程环境变量优先。启动服务前必须配置 `JWT_SECRET_KEY`（至少 32 字节）；无默认账号密码。后端测试、初始化和启动步骤见 `chemai-backend/README.md`。
Git 仓库已初始化，`.gitignore` 已排除虚拟环境、Python 缓存、`.env`、SQLite 数据库和本地工具安装文件。
已执行 `openspec init --tools codex` 初始化并刷新规格体系。出题工作台变更 `add-question-authoring-workbench` 的 29/29 项任务及 41 个场景已验收完成，两个能力同步至主规格，记录归档于 `openspec/changes/archive/2026-11-07-add-question-authoring-workbench/`。最终后端 340 项、公式 3 项、本地配置 8 项检查及前端生产构建通过；真实 DeepSeek 已在独立库通过生成、修改、审核入库及历史回读，用户人工确认原生刷新/关闭提醒及取消后文字保留。新增兼容迁移 `0002` 修复三张表六项唯一约束重名，原 `0001` 不变；默认业务库未在本轮自动升级，运行启动脚本前应停服备份。

## Codex 开发工具

题库管理已扩展为独立 `/exam-banks` 页面和 `/api/banks` API（旧 `/api/exam-banks` 兼容），支持多个题库、题目多对多加入/移除、持久排序、数量与创建时间，以及同校共同任教年级指定教师的可撤销只读分享。新增 `0003` 回填题目独立所有权和成员关系；正常业务库未自动升级。题库管理变更及最新验收见 `openspec/changes/add-question-bank-management/verification.md`。

- OpenSpec CLI `1.10.0`：已在当前项目初始化，配置位于 `openspec/config.yaml`，Codex 入口为 `$openspec-propose`。
- Gstack `1.69.0`：使用本地源码包，通过 `setup --host codex` 安装。QA 技能实际名称为 `$qa`。
- Matt Pocock skills `1.2.3`：使用本地源码包注册并安装为 Codex 插件，代码审查入口为 `$mattpocock-skills:code-review`。
- 源码、便携依赖和安装验证脚本放在 `.tools/`；Codex 用户级技能和插件注册在用户的 `.codex/` 下。
- 在 PowerShell 中执行工具命令前，先运行 `. .\.tools\env.ps1`；用户级 PATH 未修改。
- 已检查：Node.js `24.22.1`、项目 Python `3.12.3`、Git `2.56.0.windows.4`。环境加载脚本优先使用后端虚拟环境，避免调用系统默认的 Anaconda Python `3.9.12`。
- 操作约定见 `AGENTS.md`。安装与验证记录见 `.tools/INSTALLATION.md`。


## 学生障碍诊断进度

新增 `/diagnosis` 和 `/api/diagnosis`，核心 `app/services/diagnosis.py`；22条YAML迷思规则、四类原因、fusion-v1、已有完整判分记录完成后的持久自动任务、知识掌握热力图、建议/练习、教师配置覆盖和审计已实现。学生可登录但仅有本人诊断入口，旧三维数据保持兼容。兼容迁移0004未自动应用正常业务库；完整考试发布、作答录入与自动批改仍未实现。使用说明见 `chemai-backend/docs/diagnosis.md`，验收记录与任务见 `openspec/changes/add-barrier-diagnosis-engine/`。

## 自适应练习进度

新增学生 `/practice` 和教师 `/practice/manage`，后端 `/api/practice`、核心 `app/services/adaptive_practice.py`。按27号设计最近30题ZPD（40%/70%，冷启动medium）、薄弱知识点Top3和障碍矩阵生成个性化练习，AI失败题库兜底，warning新题需教师确认。支持四题型逐题作答、草稿恢复、单选即时判分、主观题AI建议及教师复核、持久任务、知识掌握及错题贡献回写；学生同时可访问本人诊断与练习。新增兼容迁移0005，开发验收未升级正常业务库；使用与隔离演示见 `chemai-backend/docs/adaptive-practice.md`，验收见 `openspec/changes/add-adaptive-practice/verification.md`。完整考试/OCR和间隔复习页面仍不在本轮范围。

## 间隔复习与错题强化进度

新增学生 `/wrong`、`/review` 与 `/wrong/training/{session_id}`；核心 `app/services/spaced_review.py`。依用户最新确认：新错题立即可复习，正确后间隔按1/3/7/14/30天推进，错误回退一档并清零连续正确，连续3次正式满分提前结束并移至已掌握历史。支持站内到期角标、隐藏答案逐题重答、草稿恢复、手动掌握、3道同知识点同难度同题型AI变式全对自动掌握；四题型、题目审核、教师复核、持久任务和知识证据复用原链路。成绩改分按事件重放，旧轮迟到结果不覆盖后续掌握或新错误；已完成考试在现有完成入口同步错题。新增兼容迁移0006，正常业务库未自动升级；使用、停服备份及隔离模拟AI演示见 `chemai-backend/docs/spaced-review.md`，验收见 `openspec/changes/add-spaced-review-and-wrong-question-training/verification.md`。本期不含每日自动练习、家长推送或完整考试/OCR。

## 学情分析与预警进度

新增教师 `/dashboard`、汇总 `/api/dashboard/` 及 `/warnings`，核心为 `app/services/learning_analytics.py`、`app/services/early_warning.py`。按来源统计正式考试/练习/复习/强化，提供知识点得分率热力图、学生下钻及Chart.js最近5场百分制平均分。最近两场不同考试均严格低于60%即时高亮，并加入第四类预警；原连续未作答、成绩下滑、高错题率规则保留，每日00:00 UTC（北京时间08:00）检查，也可手动检查。无最低题量、无冷却期，仅待处理去重，支持处理审计、改分依据解除和持久任务恢复。新增兼容迁移0007，正常业务库未自动升级；部署和全新隔离演示见 `chemai-backend/docs/dashboard.md`，验收见 `openspec/changes/add-learning-analytics-and-early-warning/verification.md`。本期不含跨班对比、PDF或家长通知。


## 答题卡OCR批改进度

化学内容保真修复新增公式证据对齐、历史页离线重建与显式采用、人工框选/表格核对、独立私有插图及题目/快照传递，保留完整结构图而不引入分子结构识别服务。迁移0016、0017仅在隔离库运行，正常业务库及部署服务未自动升级。操作及备份/回滚见 `chemai-backend/docs/ocr-content-fidelity.md`，逐场景验收见 `openspec/changes/archive/2026-11-19-fix-chemistry-ocr-content-fidelity/verification.md`。

新增教师 `/ocr-grading`（兼容 `/ocr`、`/ocr/grading`），核心 `app/services/ocr_pipeline.py`，API `/api/ocr`。按最新确认支持MinerU 4.x隔离CLI优先解析PDF、百度doc_analysis图片/逐页兜底及公式识别请求；四题型建议批改、最小试卷配置、学生页组及实际考试时间确认、逐题复核后幂等原子入库、成绩修订审计、诊断/错题/知识掌握/学情联动，另含试卷导入本人题库与三个受限工具的专用Agent确认卡。新增兼容迁移0008，仅在隔离库验收，未升级正常业务库。百度凭证由后端.env读取，不硬编码；缺配置/模型真实报错，不伪造降级或把OCR失败判错。使用、私有文件与部署见 `chemai-backend/docs/ocr-grading.md`；验收见 `openspec/changes/add-answer-sheet-ocr-grading/verification.md`。

## 学生端六页进度

新增独立Vue学生壳 `/student/login` 及首页、我的考试、自适应练习、错题复习、学情报告、个人设置六页，四栏为首页／练习／错题／我的。保留既有学生路由兼容；AI助教和七日个人计划为二级功能，复习从错题和我的进入。新增 `/api/student/*` 本人正式证据报告、冻结考试详情、持久SSE助教与私有照片确认、计划预览激活及真实会话进度；改密递增token_version撤销旧令牌，六位字母数字短期邀请由已有家长在 `/family/connect` 兑换并可即时撤销。原练习／复习／教师复核算法保持。兼容迁移0009只在隔离库验证，正常业务库未升级；使用见 `chemai-backend/docs/student-portal.md`，验收与真实供应商边界见 `openspec/changes/add-student-six-page-experience/verification.md`。


## 家长端与站内通知

新增家长 `/parent/` 三 Tab、邀请注册、多子女、安全报告与版本周报、家长持久 SSE 助教，以及学生 `/student/messages`、教师 `/notifications` 班级公告。通知覆盖正式考试出分／修订、原四类预警、周报、练习发布、计划启用、学生每日到期提醒及公告，外部渠道未接入。兼容迁移0010仅在隔离库验证；部署和回滚见 `chemai-backend/docs/parent-portal.md`，验收见 `openspec/changes/add-parent-portal-and-notifications/verification.md`。

## 学生ReAct Agent

核心新增于 `chemai-backend/app/agent/`：JWT后限流Gateway、单Agent工具/观察循环、学生学习工具及既有化学辅导、持久SSE与多步工具历史、三级记忆及AsyncSqliteStore、脱敏JSONL审计、Provider主动健康探测/熔断/故障切换。练习、复习和强化题目可打开助教弹窗并保留草稿；答案检查只给学习反馈，不写正式成绩。兼容迁移0011仅在隔离库验收，正常业务库未升级。按用户最新要求遵循29号知识辅导逻辑，额外知识条目、独立知识查询工具、审核门及知识向量索引已撤回；真实DeepSeek合成链路通过两步工具和流式正文。配置、迁移及边界见 `chemai-backend/docs/student-agent.md`，逐场景记录见 `openspec/changes/add-student-react-tutor-agent/verification.md`；变更暂不归档。

## Agent出题与题库七工具

`chemai-backend/app/agent/tools/`提供独立教师注册表：search_exam_bank、generate_questions、save_to_bank、show_exam_workbench、list_banks、delete_bank、web_search；原学生导出保持兼容。包含严格参数/结果Schema、JWT工具运行及限次/去重、本人及有效分享题源的SQL→Chroma→联网检索、RAG草稿与公式规范化/审核、草稿版本、教师确认保存/审批删除及幂等回执。删除保留题目实体。新增兼容迁移0012仅供显式升级，正常业务库未自动升级。此次按用户七工具范围实施，完整教师聊天/UI、考试列表及文档/DOCX导入不在本次交付；不恢复独立知识条目。参数、API及真实供应商未验收边界见 `chemai-backend/docs/agent-question-bank-tools.md`，验收见 `openspec/changes/add-agent-question-bank-tools/verification.md`。

## Agent诊断与学生管理七工具

新增 diagnose_barrier、show_diagnosis、show_students、weekly_report、assign_adaptive_practice、generate_learning_plan、send_learning_plan，核心在 `chemai-backend/app/agent/tools/`。复用正式诊断、ZPD和计划来源服务，四类错因与旧三维画像分别保留；Teacher全部七项，Parent仅当前绑定孩子的诊断与短周报。完整班级练习有持久逐生预览、超过50人的租约恢复和教师审批后原子发布；教师计划独立草稿/版本/幂等发送，推送后学生确认才启用。学生计划与站内通知接通原真实任务、审核和正式进度，原个人计划保持兼容。新增迁移0013仅在隔离库验收，正常业务库未升级；本轮模型使用确定性替身，无真实外部模型验收。参数、部署与回滚见 `chemai-backend/docs/agent-diagnosis-student-tools.md`，逐场景证据见 `openspec/changes/add-agent-diagnosis-student-tools/verification.md`。

## Agent辅导、OCR、记忆与报告

`chemai-backend/app/agent/tools/`新增/升级六项内容辅导、三项OCR、save_grading_results、会话总结、家长报告预览、周摘要和两个文档记忆读取工具，共15项合同。学生分步状态绑定真实回合/题目版本，canonical正文经原持久SSE输出一次；配平采用独立精确计算并保留审核覆盖限制，分子结构仅文字。OCR复用原管线、逐题核对及教师确认，增加动作租约/范围指纹和逐份提交后的恢复。按用户确认不实现update_student_profile或新辅导画像，正式档案/最近诊断/活动计划每次授权读取，AsyncSqliteStore仅best-effort缓存真实安全投影；摘要不写画像，报告预览不发布或发通知。追加迁移0014，仅隔离库验证，正常业务库未升级；真实外部模型/OCR未验收。说明见 `chemai-backend/docs/agent-content-tools.md`，15工具及两条完整浏览器链路证据见 `openspec/changes/add-agent-tutoring-ocr-memory-tools/verification.md`。

## Agent Persona 与安全护栏

`chemai-backend/app/agent/personas/` 定义 Student、Teacher、Tutor、Parent 人设，学生仅有高中专用风格；非高中或年级不明使用通用风格。`app/agent/guard.py` 提供请求级工具护栏、危险化学建议及考试代答和隐私保护；新生成内容完整审核后才通过 SSE 分段发布，旧历史仅进行有限本地风险过滤。权限、题源变化和教师确认继续使用既有业务边界。变更不新增数据库迁移，未连接正常业务库或真实模型；有限规则和模型审核不能保证任意自然语言绝对安全。配置、预算、历史及回滚说明见 `chemai-backend/docs/agent-personas-guards.md`，验收范围见 `openspec/changes/add-agent-personas-and-safety-guards/verification.md`。

## 教师聊天 MVP

新增教师 `/teacher/chat` 和 `/api/teacher/chat`，支持化学/教学/日常问答、多轮成功上下文、Markdown/KaTeX、本人持久会话、停止、失败重试和持久SSE。独立worker与0015兼容迁移，不调用教师业务工具。迁移仅用于隔离验收，未自动更新正常库或线上；说明见 `chemai-backend/docs/teacher-chat.md`，验收见 `openspec/changes/add-teacher-chat-mvp/verification.md`。
