# ChemAI 出题工作台

Vue 3 + Vite，出题入口 `/workbench`，题库管理入口 `/exam-banks`；FastAPI 使用已有 JWT 认证和 SQLite 题库。个人数据按教师和学校隔离，题库可向同校同年级指定教师只读分享，不提供默认账号。UI 沿用 DESIGN.md 的设计规范及 KaTeX/mhchem 公式预览。

## 启动

在项目根目录运行：

```powershell
.\start-workbench.ps1
```

默认地址 `http://127.0.0.1:8001/workbench`，可传 `-Port 8000`。脚本构建前端、执行 Alembic 迁移并启动 FastAPI。首次使用前，按 `chemai-backend/README.md` 的本地初始化命令创建学校和教师账号。生产部署应通过环境变量持久配置至少 32 字节的 `JWT_SECRET_KEY`；脚本未配置时只生成本进程临时密钥。

题库管理地址为 `http://127.0.0.1:8001/exam-banks`，也可从工作台侧栏进入。

教师基础聊天地址为 `http://127.0.0.1:8001/teacher/chat`，可从“AI聊天”进入。新建对话和最近对话整合在主侧栏，窄屏通过导航按钮展开；支持化学及日常问答、连续追问、Markdown/KaTeX、历史恢复、停止与失败重试。聊天不执行题库、学情、OCR或发布操作，使用和迁移说明见[教师聊天说明](../chemai-backend/docs/teacher-chat.md)。

已有业务库运行启动脚本前请先停服并做一致备份；新增 `0002` 兼容迁移会修复既有唯一约束重名，步骤及回退说明见后端 README。本次开发未自动升级业务库。

新增 `0003` 将旧题库回填为文件夹成员关系，保留题目标识、来源、审核、时间及业务引用。出现多文件夹、未分类、分享、人工排序或新元数据后，旧模型无法无损表示时会拒绝降级，恢复旧应用应使用升级前备份。

前后端分别开发时，在后端目录启动 8000 端口 API，然后在根目录执行：

```powershell
. .\.tools\env.ps1
npm --prefix chemai-frontend run dev
```

打开 Vite 输出地址的 `/workbench`，开发代理将 `/api` 转发至 8000。构建命令 `npm --prefix chemai-frontend run build`；构建完成后重新启动 FastAPI，使静态资源路由生效。

## AI 配置

推荐编辑本机 `chemai-backend/.env`，在 `LLM_API_KEY=` 后填写密钥并保存；DeepSeek 服务地址和模型已预填。若该文件不存在，从 `chemai-backend/.env.example` 复制一份并命名为 `.env`。然后在根目录运行 `./start-workbench.ps1`，已经运行的服务需要重启。

启动脚本会读取该文件，不执行其中任何表达式，也不打印值；已有非空进程环境变量优先。配置支持 `NAME=value`、整行注释、空行及包裹整值的单/双引号，不支持插值、转义或行尾注释。空值跳过，格式错误/未知项/重复项会阻止启动并仅报告行号。`.env` 已被 Git 忽略，不能提交实际密钥。

也可以在同一 PowerShell 进程设置（服务兼容 Chat Completions）：

```powershell
$env:LLM_BASE_URL = 'https://你的服务地址/v1'
$env:LLM_MODEL = '你的模型名称'
# LLM_API_KEY 通过运行环境或密钥管理设置，请勿写入仓库。
.\start-workbench.ps1
```

后端读取 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`；由启动脚本将本地 `.env` 导入环境。直接运行默认应用的 uvicorn 也会读取后端 `.env`，已有非空进程环境变量优先。缺少配置返回 503，页面显示提示，手动出题仍可用。超时 45 秒；模型响应必须通过 Pydantic 校验。AI 结果仅是浏览器内存中的草稿，不写库；教师修改、审核并确认后才入库。服务器签发的限时草稿凭据用于标记 AI 来源，客户端不能直接指定来源或审核状态。

AI 草稿生成后默认显示排版效果；点击“修改题目”，再编辑具体字段，修改时可实时查看公式效果。OCR 历史批次删除/撤销和框选操作见[工作台使用说明](../chemai-backend/docs/ocr-workbench-usability.md)，本地真实出题排查见[故障记录](../chemai-backend/docs/authoring-generation-fix.md)。

## 交付范围与审核边界

- 手动出题：题干、四选项单选/填空/计算/实验、答案、解析、四级难度、知识点标签，可创建目标题库。
- AI：输入知识点，选择题型与难度，生成单题可编辑草稿；不支持 AI 竞赛题。
- 题库管理：创建/编辑/删除文件夹，显示题目数量及创建时间，按名称/地区/年份查找；全部题目、未分类、文件夹中可按题干/知识点、题型、难度和来源筛选。支持当前页全选、批量加入、单题/批量移除，以及未筛选文件夹内的上移/下移和顺序保存。
- 同题可属于多个文件夹；删除文件夹或移除关联不删除题目，最后一个关联移除后进入未分类，出题历史仍保留。实体删除是独立操作，被考试或学习记录引用的题目不可删除。
- 创建者点击题库的“分享”，选择同校且有共同任教年级的有效教师。接收者在“分享给我”查看题目、答案、解析及保存顺序，不能修改或再次分享。创建者可撤销，账号停用、审核或任教关系变化也会使访问资格失效；双方年级由实际任教班级确定，无候选时按后端 README 的 `teach` 命令核对配置。
- 出题历史：查询本人所有保留的已入库题目，按创建时间倒序；共享题目不混入本人历史。历史不是不可变操作日志。
- 修改内容会使之前的审核及复核确认失效；保存时服务端重新审核。可解析的分子方程式若原子数不守恒则硬拦截。
- 四维审核采用保守的 MVP 规则：系数配平支持普通分子式、括号、LaTeX 下标及 Unicode 下标；条件提示覆盖部分燃烧/分解反应，产物提示覆盖部分常见不稳定物质；结构只校验可解析式的元素、括号和下标。条件和产物始终保留人工复核提示，不声称完整语义审核通过。复杂离子电荷、有机结构及带条件箭头等无法可靠处理时提示人工复核。错误选项不参加配平硬拦截，审核范围为题干和解析。
- 尚未实现设计文档中的 OCR、真题 RAG、组卷、考试发布和完整化学语义模型，本次聚焦用户指定四项功能。

## 验证

```powershell
. .\.tools\env.ps1
Set-Location chemai-backend
python -m pytest -q
```

`tests/test_workbench.py` 覆盖教师/跨校权限、CRUD、重新审核、配平、引用删除保护、输入校验及 AI 模拟响应。真实 AI 端到端调用需要配置服务凭据。

新增 `tests/test_workbench_acceptance.py` 和 `tests/test_audit_regression.py`，覆盖混合公式不降级、完整解析边界、条件局部关联、审核异常回滚、草稿令牌用途、两种来源及多页历史。公式渲染测试在根目录执行 `node --test chemai-frontend/tests/formula.test.js`。

审核按每条独立方程式处理：其他离子式或上标不再抵消已验证的配平错误；条件提示仅关联当前反应，不用另一条反应的条件证明本条完整。审核服务异常返回明确错误并拒绝本次保存。页面内覆盖草稿使用“保留草稿/放弃并继续”确认框，修改期间旧审核失效，凭据失效后清理个人编辑状态。

本轮完整验收记录见 `openspec/changes/archive/2026-11-07-add-question-authoring-workbench/verification.md`，29/29 项任务完成。真实 deepseek-flash 已在独立验收库通过生成、教师修改、重新审核、确认入库和历史检索；用户人工确认浏览器刷新、关闭均提醒，取消后文字保留。后端 340 项测试、公式 3 项测试、本地配置 8 项检查及生产构建通过。手动功能不依赖 AI 配置；四维审核的规则覆盖边界仍如上所述。

题库管理的本次验收及任务状态见 `openspec/changes/add-question-bank-management/verification.md`。新 API 主路径为 `/api/banks`，旧 `/api/exam-banks` 保留兼容；题目响应的 `bank_id` 可能为空，授权使用独立题目所有者。非空文件夹现在可删除并保留题目，这是相对旧接口的有意行为变化。


## 障碍诊断页面

`/diagnosis` 支持教师班级/考试/学生选择、学生本人报告、自动进度、文字等价知识热力图、四类证据、建议推荐、配置复核与历史。学生登录后仅显示诊断导航。后端完整判分记录是完成登记的前置条件；使用与隔离演示见 [诊断说明](../chemai-backend/docs/diagnosis.md)。

在项目根目录加载 `. .\.tools\env.ps1` 后，运行 `npm --prefix chemai-frontend test` 与 `npm --prefix chemai-frontend run build` 验证。三角色共享请求处理、工作台历史恢复及授权列表状态均有回归测试；后端全量、逐测试 ID 门禁及 CI 命令见[系统回归与 CI](../chemai-backend/docs/system-testing.md)。


答题卡批改入口 `/ocr-grading`，兼容 `/ocr` 和 `/ocr/grading`。OCR工作台按需加载，提供照片/PDF上传、原页与修正、最小试卷、页组、逐题复核、题库导入及专用对话。API沿用认证客户端，FormData由浏览器设置multipart边界，私有预览带Authorization后转blob，离开释放URL。409冲突保留本地输入，可读取服务器内容核对后明确采用版本再重试。部署配置与隔离演示见 `../chemai-backend/docs/ocr-grading.md`。


## 家长端与站内通知

家长入口 `/parent/` 使用独立 Vue3 三 Tab，保留 `/family/connect`；学生四栏不变，新增二级消息页 `/student/messages`，教师从 `/notifications` 发布班级公告。家长邀请注册、多子女切换、报告、流式助教及共享未读状态的使用和隔离验收见 [家长端说明](../chemai-backend/docs/parent-portal.md)。
