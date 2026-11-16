# 答题卡OCR批改与试卷导入

化学公式恢复、原页框选结构图、图片选项/表格核对及历史批次离线重建，见 [化学OCR图文核对](ocr-content-fidelity.md)。

历史批次删除/撤销、实时框选尺寸及公式编辑操作，见[工作台使用说明](ocr-workbench-usability.md)。

教师入口为 `/ocr-grading`，`/ocr`、`/ocr/grading`兼容同一工作台。核心编排为 `app/services/ocr_pipeline.py`，业务API在 `/api/ocr`。仅已审核、有效且当前任教本校化学班级的上传教师可访问材料；学生、家长、其他教师和撤销任教者不能读取原件或结果。

## 教师操作

1. 选择班级和材料用途：学生答题卡批改，或试卷导入题库。拖放或选择文件，上传后等待逐页预览，点击开始识别。
2. 对照原页核对OCR文字、学号、题号和公式。未知置信度、低于0.85、图表/公式不明确都需人工核对；未识别不能当作学生答错。
3. 批改时关联已有考试。没有试卷题目时，在同页配置题号、题干、四题型、标准答案、分值及知识点，单选需四选项，主观题应补解析/评分依据。已有题目须通过四维审核，warning需确认，blocked需修正。
4. 明确选择本班注册学生、实际考试时间和页面分组；同一学生可有多页，整班PDF可按页分组。同页多人需先拆分后重传。题号重复、漏识别和真空白分别核对；只有明确空白可以确认为0分。
5. AI对单选提供标准选项比较，对填空/计算/实验题按本题满分提供语义批改建议。教师可以改答案、分数和理由，并逐题确认；无模型时可直接人工录入/判分。
6. 全份确认后点击录入考试记录。按学生整份保存，其他未完成学生不阻塞已完成学生。已有该考试尝试时明确选择修订原尝试或新增，修订须原记录版本和原因，保留首次考试时间/完成时间及审计。

试卷被作答批次引用后，题目、标准答案、分值和类型冻结；改标准要复制为新试卷版本。刷新会恢复批次/学生定位及已保存草稿；未提交文字离开、关闭或刷新前有保护。409冲突保留本地文本，须核对当前版本后重新提交。

试卷导入用途先提取为草稿，缺答案/知识点须教师补充，支持合并跨页题目。保存草稿、运行四维审核、选择本人题库并明确确认后才创建正式题。逐字段区分提取/人工补充；已入库题保留来源快照，再改草稿不会覆盖旧题。本人出题历史可按OCR来源筛选并回看原卷，分享题库不授予私有原件访问权。

OCR助手绑定当前批次，只有查询进度、提出批改、提出保存三个工具。先勾选学生范围；批改/保存生成15分钟有效的确认卡，显示考试、学生和修订。必须教师实际点击才执行，保存卡不能代替逐题确认，材料修改后旧卡失效。模型失败时保留普通页面按钮操作。

## 配置与引擎

在 `chemai-backend/.env` 填写，勿将真实密钥提交Git：

```dotenv
BAIDU_OCR_API_KEY=
BAIDU_OCR_SECRET_KEY=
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
- PDF先使用隔离的MinerU 4.x CLI，读取 `docvortex.middle` 2.0输出中的真实页号及语义块；缺引擎/模型、超时/失败、空页才转图使用百度。有效MinerU页不重复付费识别，显示实际引擎和兜底原因。
- MinerU在独立Python环境部署，避免把推理依赖混入FastAPI环境。按[官方安装与模型准备说明](https://opendatalab.github.io/MinerU/quick_start/)安装4.x、准备标准档模型并用合成小PDF验证；配置CLI路径后再启用。首次解析可能下载模型，应在部署准备阶段完成，不将“CLI存在”等同于已完成实际识别测试。
- 本期未接Paddle、VLM、百度correct_edu、Office/GIF或自动生成参考答案；失败时不会伪造成功或回退字符串比较判主观题。

参考：[百度试卷分析接口](https://ai.baidu.com/ai-doc/OCR/rkibizy1d)、[百度公式识别选项](https://ai.baidu.com/tech/ocr/doc_analysis)、[MinerU输出协议](https://opendatalab.github.io/MinerU/reference/output_files/)。

## 限制与私有存储

每批1–10文件，单文件10MiB；支持JPG/JPEG/PNG/BMP/单帧WEBP/PDF，PDF最多20页/文件、100页/批次。拒绝空文件、类型伪装、损坏/加密PDF和超过2500万像素的图片。百度请求另按接口限制处理：图像最短边64像素，最长4096像素，编码表单体小于4MB。

原件与预览默认存于 `chemai-backend/data/ocr-private`，可用 `OCR_STORAGE_DIR` 指定私有可写目录，必须在公开静态目录外。下载/预览均为带鉴权接口，响应no-store；不能用公开文件URL分享。失败临时文件会清理，原件与已发布来源不自动删除，应随业务数据备份并监测磁盘容量。

## 状态、事务和学习链路

UploadSession沿用状态：UPLOADED→PREVIEWING→READY，随后IMPORTING→IMPORTED，或GRADING（完成由任务/结果表达），取消为DISCARDED。历史批次逻辑删除标记为DELETED，隐藏普通读取并隔离后续任务；撤销删除不自动重跑任务。错误保存在具体任务，不添加ERROR终态。页面另显示真实汇总状态，不把OCR完成当作正式成绩已入库。

OCRJob存SQLite，状态为pending/running/succeeded/failed/cancelled。生命周期工作器每5秒检查，租约、代次及输入指纹防止并发领取和旧结果覆盖，全进程总在途最多5个；空闲扫描不占写锁。PDFium在有界子进程逐页处理，OCR/模型调用在事务外，运行任务有租约心跳。重启只回收过期运行租约，失败手动重试；取消会隔离迟到结果并停止后续派发，不撤销已正式入库记录。

每学生整份由短写事务完成：权限/版本校验、考试尝试与答案、唯一发布回执、审计、现有完成考试/错题同步、持久诊断任务和知识掌握重算一起提交。诊断异步失败不撤销成绩，页面单独显示诊断状态。重试同请求返回同记录；供应商不支持幂等时，崩溃恢复可能重复付费调用，但不会重复生成正式学习记录。

OCR证据按教师确认的实际 `taken_at` 进入成绩趋势、ZPD、最近活动和错题来源；`completed_at`保留首次正式确认时间。旧非OCR记录时间语义保持。补录早期错误不会重新打开后来已掌握的题，成绩修订按稳定作答来源重放，不重复计错。预警仍每日/手动检查，不改为每次OCR保存实时触发。

## API分组

| 路径（`/api/ocr`下） | 操作 |
| --- | --- |
| `/capabilities`、`/batches`、`/batches/{id}` | 真实能力、上传、分页历史及批次详情 |
| `DELETE /batches/{id}`、`POST /batches/{id}/restore` | 带当前revision删除或撤销删除；保留正式题目、插图及成绩 |
| `/files/{id}/content`、`/pages/{id}/preview`、`/pages/{id}/evidence` | 私有原件、预览和只读原始证据 |
| `/pages/{id}/document`、`/content-rebuild`、`/content-adopt` | 读取派生文档、预览与采用已有证据恢复；后两项路径同属 `/pages/{id}` |
| `/pages/{id}/regions`、`/pages/{id}/extract` | 保存区域及主动按当前图文提取；裁剪/独立资产入口见图文核对说明 |
| `/batches/{id}/recognize`、`/batches/{id}/retry`、`/batches/{id}/cancel` | 显式识别、失败重试、取消 |
| `/papers`、`/papers/{id}/configuration`、`/batches/{id}/grouping` | 最小试卷及学生页组 |
| `/sheets/{id}/answers/{draft_id}`、`/batches/{id}/grade`、`/batches/{id}/publish` | 逐题复核、建议批改与正式发布 |
| `/batches/{id}/drafts`、`/drafts/{id}`、`/drafts/{id}/audit`、`/batches/{id}/import` | 题目草稿、审核和入库 |
| `/questions/{id}/source` | 本人OCR题来源追溯 |
| `/batches/{id}/agent/conversations`、`/agent/conversations/{id}/messages`、`/agent/actions/{id}/confirm` | 专用对话及人类确认卡 |

写操作带预期revision，发布/识别/批改带request_key；401未认证、403角色错误、404对象越权或不存在、409版本/依据/复核冲突、422输入不合规。批量发布/导入逐项返回成功或失败，调用方必须检查items及saved，不能只看HTTP200。

## 升级与验收

0008仅新增OCR领域表、索引和约束，不重写旧学习数据。正常业务库未在开发验收中自动升级；部署前停服并备份数据库及私有原件，再在后端执行 `python -m alembic upgrade head`。回滚优先关闭OCR工作器/入口，保留来源、成绩及题目；已有正式数据时不要直接降级删除来源表。

可重复隔离演示（仅新文件，默认模拟供应商，界面明确标注）：

```powershell
. .\.tools\env.ps1
python -X utf8 chemai-backend/scripts/ocr_demo.py --database qa-artifacts/ocr/new-demo.db --port 8014
```

账号 `ocr-teacher` / `OCR-QA-2026!`，学生 `ocr-student` 同密码；仅合成测试账号。生成照片和多页PDF位于同名 `.assets` 目录。`--real-providers`只用于已完成配置后的合成材料真实联调；不默认上传真实学生材料。测试边界及实际执行结果见本变更的 `verification.md`。

使用另一个新库并加 `--manual-only` 可验证完全无OCR/LLM配置的人工处理。恢复已有演示库须加 `--resume`，并保留本脚本生成的 `.ids.json` 标记且模式一致；脚本拒绝把普通业务库用作演示库。
