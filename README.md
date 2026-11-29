# ChemAI 智辅化学

ChemAI 是面向中学化学教师、学生和家长的自适应学习平台。教师可以把一份纸质测验变成可复用的题目和可追溯的成绩。学生可以围绕自己的错题练习、提问和复习。家长经学生授权后，可以看到孩子最近学了什么、哪些知识点还需要巩固。

可以从一份课堂测验了解 ChemAI，也可以直接浏览[教师端](#教师工作空间)、[学生端](#学生学习空间)和[家长端](#家长空间)的界面。技术实现见[ChemAI Agent 流程图](#图一-chemai-agent-流程图)和[系统架构图](#图二-系统架构图)。本地体验请从[快速启动](#快速启动)和[创建首个班级与账号](#创建首个班级与账号)开始。

仓库版本为 `0.3.0.0`。本文描述当前 `main` 分支，跨页试卷提取等后续改进列在更新日志的“未发布”部分。[版本文件](VERSION) · [更新日志](CHANGELOG.md)

## 从一份测验看 ChemAI

以高一「离子反应」课堂测验为例。学生写错了一道题，可能是概念没掌握、看漏了反应条件，也可能是计算出错。教师可以从原始答卷追到具体错因，再为这几名学生安排练习。

| 环节 | 谁来操作 | 在系统里发生什么 |
| --- | --- | --- |
| 1. 准备题目 | 教师 | 在考试工作台手动录题、修改 AI 出题草稿，或导入试卷图片和 PDF。对照原页核对方程式、上下标、表格和结构图，再将审核后的题目存入题库。 |
| 2. 录入测验 | 教师 | 在「答题卡批改」中选择已有考试，首次使用也可新建并配置试卷。按学生分组页面，逐题核对学号、作答和分数，整份确认后录入该生的成绩。漏识别的答案可以回看原件，空白作答由教师明确确认。 |
| 3. 查找错因 | 教师、学生 | 已完成的考试可以生成障碍诊断。教师查看班级分布并下钻到学生，学生回看本人的错题与依据。系统保留「未知」结果，证据不足时由教师复核。 |
| 4. 针对性练习 | 教师、学生 | 教师针对薄弱知识点向选定学生发布任务。学生逐题作答，遇到困难可以带着题目和草稿问助教。单选题即时判分，填空、计算和实验题由教师确认正式分数。 |
| 5. 复习与跟进 | 三方分别查看 | 学生从错题本进入到期复习或三题变式强化。教师查看班级知识点热力图、考试趋势和预警依据。已绑定的家长看到孩子的正式结果、周报和站内通知。 |

## 三端界面预览

截图使用演示班级和合成学习记录。点击任一缩略图可打开原图，查看导航、题目或图表细节。

### 教师工作空间

教师从 `/workbench` 登录后进入「考试工作台」。下面按左侧栏从上到下、每行从左到右排列，八个入口各展示一页。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-01-chat.png"><img src="docs/images/gallery/teacher-01-chat.png" width="520" alt="教师 AI 聊天，以氧化还原反应为例解释元素化合价的变化"></a><br><strong>AI 聊天</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-02-ocr.png"><img src="docs/images/gallery/teacher-02-ocr.png" width="520" alt="答题卡批改，上传答题卡，核对识别与批改结果"></a><br><strong>答题卡批改</strong></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-03-workbench.png"><img src="docs/images/gallery/teacher-03-workbench.png" width="520" alt="考试工作台的手动录题界面，题干、选项与四维审核并排展示"></a><br><strong>考试工作台</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-04-dashboard.png"><img src="docs/images/gallery/teacher-04-dashboard.png" width="520" alt="班级学情，查看班级知识点得分和考试趋势"></a><br><strong>班级学情</strong></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-05-warnings.png"><img src="docs/images/gallery/teacher-05-warnings.png" width="520" alt="学情预警，核对近期需要跟进的学生和原因"></a><br><strong>学情预警</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-06-diagnosis.png"><img src="docs/images/gallery/teacher-06-diagnosis.png" width="520" alt="障碍诊断，分析错题背后的学习困难"></a><br><strong>障碍诊断</strong></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-07-practice.png"><img src="docs/images/gallery/teacher-07-practice.png" width="520" alt="教师自适应练习工作台，选择知识点和学生后预览待发布的任务"></a><br><strong>自适应练习</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/teacher-08-announcements.png"><img src="docs/images/gallery/teacher-08-announcements.png" width="520" alt="班级公告，向任教班级发布站内通知"></a><br><strong>班级公告</strong></td>
</tr>
</table>

### 学生学习空间

底部导航依次是「首页」「练习」「错题」「我的」。学生还可以打开 AI 助教提问，或进入学情报告查看自己的学习记录。

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-01-home.png"><img src="docs/images/gallery/student-01-home.png" width="240" alt="首页，查看学习任务与最近进度"></a><br><strong>首页</strong></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-02-practice.png"><img src="docs/images/gallery/student-02-practice.png" width="240" alt="学生已提交一道化学式选择题，页面显示正式得分、标准答案与解析"></a><br><strong>练习</strong></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-03-wrong.png"><img src="docs/images/gallery/student-03-wrong.png" width="240" alt="错题本显示原作答、正确答案和解析，并提供三道变式练习入口"></a><br><strong>错题</strong></td>
</tr>
<tr>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-04-settings.png"><img src="docs/images/gallery/student-04-settings.png" width="240" alt="学生个人设置，包含消息、考试、学情报告与复习入口"></a><br><strong>我的</strong></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-05-tutor.png"><img src="docs/images/gallery/student-05-tutor.png" width="240" alt="AI 助教，带着化学问题向助教提问"></a><br><strong>AI 助教</strong></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/student-06-report.png"><img src="docs/images/gallery/student-06-report.png" width="240" alt="学生学情报告的化学式掌握热力图和最近五次考试得分曲线"></a><br><strong>学情报告</strong></td>
</tr>
</table>

### 家长空间

家长从「概览」进入孩子的学习空间，在「学习报告」查看周总结，在「消息」接收更新。右上角的「家庭授权」管理绑定关系。

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/parent-overview.png"><img src="docs/images/gallery/parent-overview.png" width="244" alt="家长概览，显示孩子最近一次考试得分和待巩固的知识点"></a><br><strong>概览</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/parent-report.png"><img src="docs/images/gallery/parent-report.png" width="244" alt="学习报告，阅读按周汇总的学习记录"></a><br><strong>学习报告</strong></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/parent-messages.png"><img src="docs/images/gallery/parent-messages.png" width="244" alt="消息，查看周报、预警和班级通知"></a><br><strong>消息</strong></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/parent-bindings.png"><img src="docs/images/gallery/parent-bindings.png" width="244" alt="家长查看已绑定的孩子，也可用学生分享的邀请码建立新绑定"></a><br><strong>家庭授权</strong></td>
</tr>
</table>

## 三类用户如何使用

### 教师端

| 入口 | 能完成的工作 |
| --- | --- |
| 考试工作台 `/workbench` | 手动出题、生成并编辑 AI 草稿、审核入库、查出题历史。化学审核检查配平、反应条件、产物和结构表达，复杂情形会提示人工核对。 |
| 试卷导入 `/workbench?mode=ocr` | 从空白卷或带答案的资料中提取题目。可核对跨页续文、框选原图、调整表格和图片选项。优先保留原文答案与解析，缺失项供教师补充，推断的知识点会标明来源。 |
| 题库管理 `/exam-banks` | 一道题可加入多个题库，支持筛选、排序和移出。教师可向同校且共同任教一个年级的指定教师开放只读分享，也可撤销。 |
| 答题卡批改 `/ocr-grading` | 将已作答的材料关联到考试和学生，查看原页与识别结果，调整建议分，确认后写入成绩。对已有尝试可选择新增或修订，修订保留原因及版本。 |
| 诊断、练习与学情 | 在 `/diagnosis` 查看错因，在 `/practice/manage` 发布练习和复核主观题。在 `/dashboard` 查看任教班级，在 `/warnings` 处理连续未作答、成绩下滑、高错题率和连续低分预警。 |
| 聊天与公告 | `/teacher/chat` 支持多轮问答、历史会话、停止和重试。出题、批改和发布各自在对应工作台执行。教师可在 `/notifications` 向任教班级的学生或家长发站内公告。 |

### 学生端

- **看自己的学习记录。** 从 `/student/login` 登录，在首页继续任务，从「我的考试」回看已确认的结果。个人报告分别展示考试、练习、复习和强化，未覆盖的知识点显示为暂无样本。
- **按薄弱处练习。** 练习使用近期已确认作答调整难度。学生可以保存草稿，或在题目内打开化学助教获取分步提示，关闭后继续原题。聊天内容独立保存，成绩由作答和批改流程产生。
- **把错题练到能独立完成。** 错题本支持按知识点查看、遮住答案重做和三题变式强化。间隔复习采用 1、3、7、14、30 天的档位，答错会回退，连续三次正式满分可提前结束本轮。
- **安排接下来七天。** 学生可查看并确认个人计划草稿，从计划进入已发布任务、到期复习和本人错题。完成进度依据实际学习记录更新。[学生空间](chemai-backend/docs/student-portal.md) · [化学助教](chemai-backend/docs/student-agent.md) · [复习规则](chemai-backend/docs/spaced-review.md)

### 家长端

学生在个人设置中生成有效期十分钟的一次性邀请码。新家长从 `/parent/register` 注册并绑定；已有账号从 `/parent/login` 登录，在「家庭授权」兑换。家长可以切换已绑定的孩子，查看考试趋势、知识点得分率、每周学习报告和站内公告。家庭助教基于当前孩子的授权汇总答疑。原始答卷、学生私聊和教师内部备注仅对各自有权的用户开放；解除绑定后，家长对这个孩子的访问随即失效。[家长端与站内通知](chemai-backend/docs/parent-portal.md)

## 系统架构

两张图均可点击查看原图。

### 图一 ChemAI Agent 流程图

学生说「打开错题本」和问「这道离子反应题应该先看哪个条件」，会走图中的两条分支。前一句能匹配已知学习页面，界面显示可点击的导航按钮。后一句进入辅导流程，助教在当前学生有权查看的题目和作答草稿范围内组织提示。

[![图 1，ChemAI Agent 流程图。显式导航请求通向学习页面，辅导请求进入推理、工具检查、执行和观察循环，最后向用户返回答复。](docs/images/agent-workflow.png)](docs/images/agent-workflow.png)

1. **判断怎样回应。** 当前学生入口先核对身份与提问频率。运行时处理明确的安全提示和页面导航，其余提问再做语义分类，决定进入辅导、请求澄清或返回安全提示。
2. **决定是否调用工具。** 学生 ReAct 循环可以直接准备答复，也可以请求一个工具。执行前，`GuardState` 检查参数与前置条件、调用次数、重复请求和所需确认。工具返回的结构化结果供下一步决策使用。当前实现每轮最多 6 次决策、4 次新工具调用、10 次模型请求，总时限 120 秒。
3. **交付提示并支持重连。** 页面可先显示处理阶段和工具进度。候选正文经审核后通过 SSE（服务器发送事件）分段送达。图中用 Checkpoint 表示恢复历史上下文的设计。当前实现将会话和事件保存在 SQLite，断线后按事件编号续读。后续提问可使用经授权的近期对话，以及从正式学习记录生成的摘要。成绩仍由作答和批改流程更新。

[学生助教运行时](chemai-backend/app/agent/runtime.py) · [工具与内容审核](chemai-backend/docs/agent-personas-guards.md) · [会话、记忆与事件回放](chemai-backend/docs/student-agent.md)

### 图二 系统架构图

这张设计图从上到下展示谁在使用 ChemAI、请求如何经过认证，以及题库、批改、练习和学情服务如何读写数据。首版提供教师、学生和家长三个 Vue 3 Web 入口，由 FastAPI 同时提供页面和 API。图中的桌面封装和 MySQL 属于设计选项，当前部署使用浏览器和 SQLite。

[![图 2，ChemAI 系统架构图。自上而下依次为用户入口、API 网关、Agent 编排、教学工具、业务服务与数据存储。](docs/images/system-architecture.png)](docs/images/system-architecture.png)

以一份答题卡为例，可以沿图中的三层追踪一道题的分数怎样进入学情报告。

- **用户入口与 API 网关**　教师从浏览器上传答题卡。服务先验证登录身份，再核对教师是否任教该班。学生只能读取本人的学习记录，家长查看已绑定孩子的授权汇总。图中的 Tutor 是助教的工作身份，账号角色共有教师、学生、家长三种。
- **教学工具与业务服务**　教师在批改工作台调用 OCR，逐题核对答卷、识别文本和建议分。教师确认后，考试服务写入正式成绩，学情服务据此更新统计。这条路径直接调用业务 API。教师基础聊天有独立的会话和历史。
- **存储与外部服务**　成绩和修订记录存入 SQLite，原始答卷与题目插图保存在受权限控制的文件目录。文字、公式识别可接入百度 OCR，PDF 可选用 MinerU。图中列出的模型由部署者配置；题库配置嵌入模型后，还可用 Chroma 在有权访问的题目中做语义检索。

[题目审核与共享模块](chemai-backend/docs/module-boundaries.md) · [答题卡批改流程](chemai-backend/docs/ocr-grading.md) · [题库检索与权限](chemai-backend/docs/agent-question-bank-tools.md) · [部署配置](deploy/README.md)

## 快速启动

先获取源码。以下命令从仓库根目录开始，两种启动方式任选其一。

```sh
git clone https://github.com/lcggg376/chemai-project.git
cd chemai-project
```

### 方式一：Docker Compose

适合体验完整应用或在单台服务器部署。需要支持 Linux 容器的 Docker 与 Compose v2。首次启动时复制模板，并生成一个至少 32 字节的随机 JWT 密钥。把生成值填到本机 `.env.production` 的 `JWT_SECRET_KEY`，后续重启沿用同一密钥。已配置的环境直接使用原文件。

```sh
test -f .env.production || cp .env.production.example .env.production
docker run --rm python:3.12-slim-bookworm python -c "import secrets; print(secrets.token_hex(32))"
```

```sh
docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production up --build -d
docker compose --env-file .env.production ps
```

容器启动时先升级数据库，再启动服务。默认打开 `http://127.0.0.1:8000/workbench`。若启动失败，可运行 `docker compose --env-file .env.production logs --tail=100 app` 查看迁移或配置错误。使用 Windows PowerShell 时，第一行改为 `if (!(Test-Path .env.production)) { Copy-Item .env.production.example .env.production }`。[部署与备份](deploy/README.md)

### 方式二：Windows 本地开发

使用 Python 3.12、Node.js 24 和 npm。在项目根目录打开 PowerShell，安装依赖并构建页面。已配备项目便携工具的工作区会加载它们，新克隆可直接使用系统安装的运行环境。

```powershell
if (Test-Path .\.tools\env.ps1) { . .\.tools\env.ps1 }
python -m venv chemai-backend/.venv
& .\chemai-backend\.venv\Scripts\python.exe -m pip install -r chemai-backend/requirements.txt
npm --prefix chemai-frontend ci
npm --prefix chemai-frontend run build
Set-Location chemai-backend
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

将刚生成的值填入 `chemai-backend/.env` 的 `JWT_SECRET_KEY`。上述复制操作仅用于首次配置。在同一终端运行迁移并启动应用。

```powershell
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001
```

打开 `http://127.0.0.1:8001/workbench`。同一地址下的 `/student/login`、`/parent/login` 和 `/docs` 分别是学生入口、家长入口和交互式 API 文档。访问 `/` 会返回 `{"message":"ChemAI API is running"}`。本地默认数据库为 `chemai-backend/data/chemai.db`。如需覆盖路径，请为迁移、开户和启动终端设置相同的 `DATABASE_URL`。

## 创建首个班级与账号

新数据库从空学校开始。以下示例建立一个班、一名任课教师和一名学生。Docker 用户在仓库根目录运行下列命令进入应用容器，完成开户后输入 `exit` 返回宿主机。

```sh
docker compose --env-file .env.production exec app sh
```

在容器中逐行执行下面的命令。本地 Windows 用户请另开 PowerShell，进入 `chemai-backend`，将每行开头的 `python` 换成 `.\.venv\Scripts\python.exe`。两次开户都会提示输入并确认 12–128 个字符的密码。

```sh
python -m app.cli school --name "示例中学"
python -m app.cli grade --school-id 1 --name "高一" --year 2026
python -m app.cli class --grade-id 1 --name "一班"
python -m app.cli account --role teacher --username teacher1 --display-name "示例教师" --school-id 1
python -m app.cli account --role student --username student1 --display-name "示例学生" --class-id 1 --student-number 001
python -m app.cli teach --teacher-id 1 --class-id 1
```

示例中的 `1` 适用于全新空库中首次创建的学校、年级、班级和教师档案。在已有库，请使用实际记录的 ID。`account` 命令打印账号 ID，`teach --teacher-id` 需要教师档案 ID；教师登录后的 `GET /api/auth/me` 同时返回 `account_id` 与 `profile_id`，这里取 `profile_id`。

**首次体验可以从手动出题开始，无需模型或 OCR 凭证。**

1. 用 `teacher1` 登录 `/workbench?mode=manual`，录入一道题，填写答案、解析及知识点，然后运行审核。
2. 在「确认并入库」区域填写新题库名称，例如「高一离子反应」，点击「创建」。选中目标题库，核对题干、答案和解析后勾选人工复核，再点击「确认入库」。打开「题库管理」即可找到刚保存的题。
3. 用 `student1` 登录 `/student/login`，在个人设置生成邀请码。用另一个浏览器窗口打开 `/parent/register`，完成绑定后即可查看这个孩子的家长端概览。新班级尚无成绩时，概览会显示暂无学习记录。

## 模型、识别与数据配置

| 配置 | 何时需要 | 用途 |
| --- | --- | --- |
| `JWT_SECRET_KEY` | 每次启动均需要 | 用于签发和校验登录令牌。使用同一个随机密钥，并只保存在本机配置或部署环境中。 |
| `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` | 启用 AI 功能时一起填写 | 连接兼容 Chat Completions 的主模型，用于 AI 出题、助教、建议批改等。学生助教还要求上游支持结构化工具调用与流式正文。 |
| `BAIDU_OCR_API_KEY`、`BAIDU_OCR_SECRET_KEY` | 使用百度文字及公式识别时 | 需在供应商侧开通相应的文档分析、公式识别能力。PDF 可另外配置 `MINERU_EXECUTABLE`；默认镜像中未安装 MinerU。 |
| `DATABASE_URL`、`OCR_STORAGE_DIR`、`STUDENT_STORAGE_DIR`、`AGENT_STORAGE_DIR` | 迁移存储或自定义目录时 | 分别指定 SQLite、OCR 私有材料、学生附件和助教数据的位置。容器模板将这些数据放入同一持久卷。 |

更多可选设置包括助教备用模型、向量检索和搜索服务。开发环境使用[后端配置模板](chemai-backend/.env.example)，容器使用[部署配置模板](.env.production.example)。选择外部模型或识别服务时，相应请求会使用所配置的供应商；试运行可使用合成试卷和示例账号。

## 测试与维护

从项目根目录另开 PowerShell，使用前面创建的虚拟环境。下列命令运行前端测试、构建页面，再在隔离的数据库配置下运行后端回归。

```powershell
if (Test-Path .\.tools\env.ps1) { . .\.tools\env.ps1 }
& .\chemai-backend\.venv\Scripts\python.exe -m pip install -r chemai-backend/requirements-dev.txt
npm --prefix chemai-frontend test
npm --prefix chemai-frontend run build
$env:DATABASE_URL = 'sqlite:///' + ((Join-Path $env:TEMP 'chemai-test-unused.db').Replace('\', '/'))
$env:PRACTICE_REAL_VERIFY = '0'
$env:PARENT_WORKER_ENABLED = '0'
Set-Location chemai-backend
& .\.venv\Scripts\python.exe -m pytest -q -W error::DeprecationWarning --tb=short
```

GitHub Actions 在 PR 和主分支推送时执行回归，还检查依赖、备份恢复、API 认证覆盖、本地配置和逐项测试基线。真实模型的化学正确性、复杂手写公式和跨页图表识别需要带样本单独验收。[系统回归说明](chemai-backend/docs/system-testing.md) · [CI 工作流](.github/workflows/system-regression.yml)

生产部署采用单个应用实例、一个 Uvicorn worker 和 SQLite 命名卷。升级已有部署前，先停服并备份完整数据卷，保留数据库、WAL 和私有文件；恢复时使用与备份匹配的应用版本。对外提供访问时，通过 HTTPS 反向代理转发并保留 SSE 流式响应。[部署、升级与恢复手册](deploy/README.md)

## 仓库导航

| 路径 | 从这里可以找到 |
| --- | --- |
| [chemai-frontend/](chemai-frontend/) | Vue 三端页面、化学排版、交互测试和前端构建 |
| [chemai-backend/main.py](chemai-backend/main.py) · [app/](chemai-backend/app/) | FastAPI 入口、认证、实体模型、业务 API 与后台任务 |
| [app/services/](chemai-backend/app/services/) · [app/agent/](chemai-backend/app/agent/) | 题目审核、OCR、诊断、选题、复习调度，以及助教工具与授权 |
| [alembic/versions/](chemai-backend/alembic/versions/) · [后端测试](chemai-backend/tests/) | 数据库迁移与回归用例 |
| [deploy/](deploy/) · [scripts/](scripts/) | 容器启停、备份恢复、回归基线和检查脚本 |
| [openspec/](openspec/) · [设计规范](DESIGN.md) · [更新日志](CHANGELOG.md) | 功能规格、历次变更和验收记录，以及界面与版本演进 |

如需追踪具体业务规则，可从[化学 OCR 图文核对](chemai-backend/docs/ocr-content-fidelity.md)、[答题卡批改](chemai-backend/docs/ocr-grading.md)、[障碍诊断](chemai-backend/docs/diagnosis.md)或[自适应选题与评分](chemai-backend/docs/adaptive-practice.md)进入。
