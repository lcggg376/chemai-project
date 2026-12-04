# 答题卡OCR批改与试卷导入

化学公式恢复、原页框选结构图、图片选项/表格核对及历史批次离线重建，见 [化学OCR图文核对](ocr-content-fidelity.md)。

历史批次删除/撤销、实时框选尺寸及公式编辑操作，见[工作台使用说明](ocr-workbench-usability.md)。

答题卡批改入口为 `/ocr-grading`，`/ocr` 和 `/ocr/grading` 兼容该入口。试卷题目导入入口为 `/workbench?mode=ocr`。核心编排在 `app/services/ocr_pipeline.py`，业务 API 在 `/api/ocr`。材料仅供上传者读取，访问时需通过教师资格及当前任教权限校验。

## 教师操作

1. 在答题卡批改入口选择班级。拖放或选择文件，上传后等待逐页预览，点击“开始识别”。
2. 对照原页核对OCR文字、学号、题号和公式。未知置信度、低于0.85、图表/公式不明确都需人工核对；未识别不能当作学生答错。
3. 批改时关联已有考试。没有试卷题目时，在同页配置题号、题干、四题型、标准答案、分值及知识点，单选需四选项，主观题应补解析/评分依据。已有题目须通过四维审核，warning需确认，blocked需修正。
4. 明确选择本班注册学生、实际考试时间和页面分组；同一学生可有多页，整班PDF可按页分组。同页多人需先拆分后重传。题号重复、漏识别和真空白分别核对；只有明确空白可以确认为0分。
5. AI对单选提供标准选项比较，对填空/计算/实验题按本题满分提供语义批改建议。教师可以改答案、分数和理由，并逐题确认；无模型时可直接人工录入/判分。
6. 全份确认后点击录入考试记录。按学生整份保存，其他未完成学生不阻塞已完成学生。已有该考试尝试时明确选择修订原尝试或新增，修订须原记录版本和原因，保留首次考试时间/完成时间及审计。

试卷被作答批次引用后，题目、标准答案、分值和类型冻结；改标准要复制为新试卷版本。刷新会恢复批次/学生定位及已保存草稿；未提交文字离开、关闭或刷新前有保护。409冲突保留本地文本，须核对当前版本后重新提交。

导入试卷时，点击“开始识别”，有来源完整的题目后点击“提取已识别题目”。有失败页时，可先核对及入库完整题目，再使用“重试失败页”补齐识别并再次提取。缺答案或知识点的草稿需教师补充。保存草稿、运行四维审核、选择本人题库并确认后才创建正式题。已入库题保留来源快照和回执。本人出题历史可按 OCR 来源筛选并回看原卷，私有原件继续受上传者权限保护。

OCR助手绑定当前批次，只有查询进度、提出批改、提出保存三个工具。先勾选学生范围；批改/保存生成15分钟有效的确认卡，显示考试、学生和修订。必须教师实际点击才执行，保存卡不能代替逐题确认，材料修改后旧卡失效。模型失败时保留普通页面按钮操作。

## 配置与引擎

在 `chemai-backend/.env` 填写，勿将真实密钥提交Git：

```dotenv
BAIDU_OCR_API_KEY=
BAIDU_OCR_SECRET_KEY=
# 同一进程中使用同一百度凭据的请求共用发送额度
BAIDU_OCR_REQUESTS_PER_SECOND=1
BAIDU_OCR_MAX_IN_FLIGHT=2
LLM_API_KEY=
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
# 独立MinerU 4.x环境中的mineru-kit，不是旧版mineru命令
# MINERU_EXECUTABLE=G:/tools/mineru/.venv/Scripts/mineru-kit.exe
MINERU_TIMEOUT_SECONDS=300
# OCR_STORAGE_DIR=G:/private/chemai-ocr
```

直接运行uvicorn及根启动脚本均读取后端 `.env`，非空进程环境变量优先；JWT仍需至少32字节随机密钥。OCR、MinerU和LLM能力分别报告，缺配置不阻止应用启动。能力接口不执行付费探测，也不因仅存在可执行程序就宣称MinerU模型就绪。

- 图片使用百度 `doc_analysis`，需为该百度应用开通试卷分析能力；请求手写/印刷混排及公式识别。文本/位置/置信度按真实响应处理，不保证所有手写化学式、结构图和上下标可靠。
- 百度返回非空 `words_result` 时，以融合行作为正文基底；独立 `formula_result` 仅在区域与文字锚点唯一对应时恢复丢失的公式，不直接叠加所有集合。原行、原公式及完整响应保持不变，恢复值单独保存在版本化派生文档中。融合行没有可靠置信度时仍按未知处理；缺坐标、方向未校准或多候选冲突会保留原文并列出需核对原因，不推测答案或补造符号。
- PDF 可直接转图使用已配置的百度。已有可用 MinerU 时，系统优先以其真实页号读取有效语义块，并用百度处理无法获取语义块的页面。MinerU 是可选引擎。已有环境通过 `MINERU_EXECUTABLE` 指定 CLI，模型就绪状况可用合成 PDF 验证。
- 本期未接Paddle、VLM、百度correct_edu、Office/GIF或自动生成参考答案；失败时不会伪造成功或回退字符串比较判主观题。

参考：[百度试卷分析接口](https://ai.baidu.com/ai-doc/OCR/rkibizy1d)、[百度公式识别选项](https://ai.baidu.com/tech/ocr/doc_analysis)、[MinerU输出协议](https://opendatalab.github.io/MinerU/reference/output_files/)。

## 限制与私有存储

每批1–10文件，单文件10MiB；支持JPG/JPEG/PNG/BMP/单帧WEBP/PDF，PDF最多20页/文件、100页/批次。拒绝空文件、类型伪装、损坏/加密PDF和超过2500万像素的图片。百度请求另按接口限制处理：图像最短边64像素，最长4096像素，编码表单体小于4MB。

原件与预览默认存于 `chemai-backend/data/ocr-private`，可用 `OCR_STORAGE_DIR` 指定私有可写目录，必须在公开静态目录外。下载/预览均为带鉴权接口，响应no-store；不能用公开文件URL分享。失败临时文件会清理，原件与已发布来源不自动删除，应随业务数据备份并监测磁盘容量。

## 状态、事务和学习链路

UploadSession沿用状态：UPLOADED→PREVIEWING→READY，随后IMPORTING→IMPORTED，或GRADING（完成由任务/结果表达），取消为DISCARDED。历史批次逻辑删除标记为DELETED，隐藏普通读取并隔离后续任务；撤销删除不自动重跑任务。错误保存在具体任务，不添加ERROR终态。页面另显示真实汇总状态，不把OCR完成当作正式成绩已入库。

OCRJob 存于 SQLite。后台最多同时运行 5 个任务，空出的槽位继续领取已就绪任务。使用同一百度凭据的试卷、答题卡和学生附件在同一进程内共用实际发送速率及在途请求上限，参数由 `BAIDU_OCR_REQUESTS_PER_SECOND` 和 `BAIDU_OCR_MAX_IN_FLIGHT` 控制。试卷遇临时限流时自动延迟重试，最早重试时间和重试进度在重启后可恢复。当前失败且可重试的页面可由教师再次提交。

PDFium 在有界子进程处理页面。OCR 和模型调用在事务外执行，任务租约有心跳并在到期后回收。取消后隔离迟到结果，已入库记录仍可追溯。

每学生整份由短写事务完成：权限/版本校验、考试尝试与答案、唯一发布回执、审计、现有完成考试/错题同步、持久诊断任务和知识掌握重算一起提交。诊断异步失败不撤销成绩，页面单独显示诊断状态。重试同请求返回同记录；供应商不支持幂等时，崩溃恢复可能重复付费调用，但不会重复生成正式学习记录。

OCR证据按教师确认的实际 `taken_at` 进入成绩趋势、ZPD、最近活动和错题来源；`completed_at`保留首次正式确认时间。旧非OCR记录时间语义保持。补录早期错误不会重新打开后来已掌握的题，成绩修订按稳定作答来源重放，不重复计错。预警仍每日/手动检查，不改为每次OCR保存实时触发。

## API分组

| 路径（`/api/ocr`下） | 操作 |
| --- | --- |
| `/capabilities`、`/batches`、`/batches/{id}` | 真实能力、上传、分页历史及批次详情。试卷轮询使用 `?view=progress` |
| `DELETE /batches/{id}`、`POST /batches/{id}/restore` | 带当前revision删除或撤销删除；保留正式题目、插图及成绩 |
| `/files/{id}/content`、`/pages/{id}/preview`、`/pages/{id}/evidence` | 私有原件、预览和只读原始证据 |
| `/pages/{id}/document`、`/content-rebuild`、`/content-adopt` | 读取派生文档、预览与采用已有证据恢复；后两项路径同属 `/pages/{id}` |
| `/pages/{id}/regions`、`/pages/{id}/extract` | 保存区域及主动按当前图文提取；裁剪/独立资产入口见图文核对说明 |
| `/batches/{id}/recognize`、`/batches/{id}/retry`、`/batches/{id}/cancel` | 显式识别、失败重试、取消 |
| `/batches/{id}/extract`、`/batches/{id}/paper-groups` | 显式提取来源完整的试卷题目、确认同卷文件顺序 |
| `/papers`、`/papers/{id}/configuration`、`/batches/{id}/grouping` | 最小试卷及学生页组 |
| `/sheets/{id}/answers/{draft_id}`、`/batches/{id}/grade`、`/batches/{id}/publish` | 逐题复核、建议批改与正式发布 |
| `/batches/{id}/drafts`、`/drafts/{id}`、`/drafts/{id}/audit`、`/batches/{id}/import` | 题目草稿、审核和入库 |
| `/questions/{id}/source` | 本人OCR题来源追溯 |
| `/batches/{id}/agent/conversations`、`/agent/conversations/{id}/messages`、`/agent/actions/{id}/confirm` | 专用对话及人类确认卡 |

写操作带预期revision，发布/识别/批改带request_key；401未认证、403角色错误、404对象越权或不存在、409版本/依据/复核冲突、422输入不合规。批量发布/导入逐项返回成功或失败，调用方必须检查items及saved，不能只看HTTP200。

## 升级与验收

OCR 表从 `0008` 起建立。`0018` 增加试卷来源和识别重试状态，并停止升级前尚未完成的自动试卷提取。部署前停服并备份数据库及私有原件，再在后端执行 `python -m alembic upgrade head`。如需回滚，停服并从同一时点恢复数据库、私有原件及兼容代码。

可重复隔离演示（仅新文件，默认模拟供应商，界面明确标注）：

```powershell
. .\.tools\env.ps1
python -X utf8 chemai-backend/scripts/ocr_demo.py --database qa-artifacts/ocr/new-demo.db --port 8014
```

合成教师账号为 `ocr-teacher`，学生账号为 `ocr-student`，密码均为 `OCR-QA-2026!`。脚本生成的图片和多页 PDF 位于同名 `.assets` 目录。真实供应商联调时，使用一个新的隔离数据库，指定 `--real-providers`，仅提交该目录中的合成材料。离线回放验证已记录的输入与识别结果，真实联调验证新发出的百度和文本模型请求。

使用另一个新库并加 `--manual-only` 可验证完全无OCR/LLM配置的人工处理。恢复已有演示库须加 `--resume`，并保留本脚本生成的 `.ids.json` 标记且模式一致；脚本拒绝把普通业务库用作演示库。
