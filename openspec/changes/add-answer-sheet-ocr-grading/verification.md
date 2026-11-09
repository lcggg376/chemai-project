# OCR实施验收记录

日期：2026-11-09（Asia/Shanghai）。变更：`add-answer-sheet-ocr-grading`，schema为spec-driven。

## 结果与边界

代码实现与隔离验收通过。入口为 `/ocr-grading`，兼容 `/ocr`、`/ocr/grading`；核心编排位于 `chemai-backend/app/services/ocr_pipeline.py`。按用户实施前最新确认接入MinerU＋百度双引擎，保留教师逐题复核后自动正式入库，包含试卷导入本人题库与专用Agent。

真实百度/MinerU模型联调未执行：只读能力检查确认百度凭证未配置、MinerU CLI未配置，LLM已配置。未读取或输出真实密钥值，未调用真实OCR，也未将模拟结果当成真实识别效果或准确率证明。1项需显式开启的真实AI集成测试跳过。正常业务库未升级，0008仅应用于可丢弃测试库及有明确标记的合成演示库。

另行执行了已配置LLM的真实OCR主观题评分调用：合成的2 mol水质量计算题，实际满分6分，返回6分及非空评分依据和解释。没有发送真实学生材料；仅保留[脱敏结果](evidence/real-llm-result.json)。这验证了真实评分服务连通和返回契约，不代表真实OCR准确率已验证。

## 自动检查

| 检查 | 结果 |
| --- | --- |
| 后端全量 `python -m pytest -q --tb=short` | 556 passed、1 skipped；后续新增多人页/失败重试/外班学生等边界由OCR定向回归覆盖 |
| OCR最新定向 `python -m pytest tests/test_ocr.py -q --tb=short` | 45 passed |
| 前端 `node --test --test-isolation=none chemai-frontend/tests/*.test.js` | 51 passed，包含6项OCR组件/路由/冲突检查 |
| `npm --prefix chemai-frontend run build` | 通过；OCR工作台单独按需加载；原公共主包仍有Vite的500KB体积提示 |
| OpenSpec strict与diff空白检查 | 通过；最终任务55/55完成，状态all_done |
| Alembic | 空库升级；0007旧数据升级、降级、再升级；旧记录和既有唯一约束保持；外键检查通过 |

Node测试使用已安装Node的 `--test-isolation=none`，避免Windows沙箱对子进程的额外限制。项目为Vue/JavaScript，没有独立TypeScript检查脚本，采用组件编译、生产构建与实际组件状态测试。

## 浏览器验收

使用已安装Gstack browse检查真实页面，并将完整流程固化为 `chemai-frontend/tests/ocr-e2e.cjs`，复用项目已有Playwright/Chromium。供应商夹具只存在于显式的隔离演示启动器，正常应用不含模拟成功路径。

最终5条流程全部通过，pageErrors为空，机器结果见 [results.json](evidence/results.json)：

1. 照片上传→预览→识别→选择本班学生与已有四题型考试→确认页组→建议批改→逐题教师确认；计算题从AI建议3分人工改为5分。点击Agent保存卡前正式记录数量不变，点击后只新增一份 **17/24** 分记录。
2. 390×844窄屏无水平溢出；刷新保留batch/sheet深链接，恢复原件及已保存结果。
3. 两页PDF中，一页采用MinerU夹具，另一页百度兜底；教师合并两页来源、明确题号、审核warning后确认入本人题库；正式题目可通过来源链接回看原批次，保留两页出处。
4. 正式成绩进入 `/dashboard`，班级考试均分及知识点得分率显示 **70.8%**，不依赖诊断模型成功。
5. 在另一个真实未配置百度/MinerU/LLM的隔离服务中，上传、预览、人工填写四题型作答和最终分数后正式入库；没有创建OCR、提取或AI批改调用任务。

演示库中的诊断工作器显式关闭，页面验证的是持久诊断排队状态，未把pending宣称为已生成诊断。诊断失败/重试、错题贡献、较早错误与更晚掌握、ZPD及知识掌握更新由后端集成/回归检查覆盖。

截图已读取并检查：

- [教师复核与Agent保存](evidence/review-desktop.png)
- [390px窄屏](evidence/review-mobile.png)
- [PDF题目导入与来源](evidence/import-desktop.png)
- [正式学情联动](evidence/dashboard-linked.png)
- [无供应商配置的人工入库](evidence/manual-no-provider.png)

## 需求追踪

下表测试均位于 `chemai-backend/tests/test_ocr.py`，前端和浏览器补充项另列。既有题库、审核、诊断、练习、复习及预警契约还由全量回归覆盖。

| 规格需求 | 验证证据 |
| --- | --- |
| 教师权限与私有材料 | 私有下载/预览401、403、跨教师404；撤销任教；私有目录不可配置到公开静态目录；前端授权失效清缓存 |
| 有界批量上传与逐页预览 | 实际JPEG/PNG/BMP/WEBP/PDF；伪装、空文件、10MiB、11文件、21页、像素、多帧及传输体上限；PDF任意cwd渲染 |
| 双引擎OCR与真实能力状态 | MinerU 4.x协议/页号夹具、PDF部分页兜底、百度令牌刷新/公式参数、缺失/.84置信度、额度和未配置错误；不伪造VLM |
| 修正、分组与变更失效 | 同页多人显式阻断、外班/未知学生/页面冲突拒绝、原始证据不可覆盖、教师修改后旧OCR不能回写；确认页组浏览器流程 |
| 可恢复任务和取消语义 | 双工作器领取、过期租约恢复、仅重试失败页、取消隔离迟到结果、GET不创建任务；5秒轮询停止组件检查 |
| 最小试卷配置与冻结依据 | 四题型最小配置与现有考试采用、冻结类型旁路保护、题号/满分/字段/所有权校验；审核复用既有blocked/warning规则 |
| 人工核对学生及题号覆盖 | 未识别空白阻断与教师明确空白0分对照、注册学生/班级/page唯一约束、完整覆盖清单与人工处理未知/重复题号 |
| 四题型建议批改与教师控制 | 三类主观题按6分满分、部分分、越界/NaN/负分/多余小数拒绝，单选标准对比，未确认不发布；四题型浏览器复核 |
| 幂等保存、尝试归属与成绩修订 | 响应重试返回同记录、逐学生部分成功、同步失败整份回滚、原尝试改分审计与首次时间保持、并发版本冲突 |
| 复用现有正式学习链路 | 正式记录/诊断任务/错题/知识掌握同事务，部分分计错，修订撤销贡献；晚录入不用今日时间且不重开后来掌握；dashboard浏览器证据 |
| 复核界面与交互恢复 | 预览受保护blob、深链接刷新、窄屏、迟到响应保护、未保存离开保护；409比较服务器后显式采用版本、保留本地文字 |
| 原文约束的四题型草稿 | 提取保留来源，缺答案/知识点草稿不得入库，跨页人工合并；实际PDF导入与两页出处断言 |
| 审核与本人题库保存 | 当前内容指纹审核、缺字段拒绝、blocked/warning及本人题库守卫；已入库再改草稿不改正式题及原始来源快照 |
| 逐题结果及幂等导入 | 重试返回同Question/成员、部分缺答案逐项失败不伪报全部成功、取消保留正式题、同文件须显式重处理 |
| 专用对话及受限工具 | 三工具白名单、显式选择范围、不猜测批次、查询只读；浏览器Agent范围选择 |
| 教师确认卡与版本绑定 | 不接受模型confirmed授权、实际点击前无正式记录、卡片变更409、双击幂等和跨教师404；保存卡不代替逐题确认 |
| 可信结果、故障和审计 | 消息/动作/回执持久化、严格工具JSON、失败可人工、回复不伪报结果；无配置人工流程和页面错误监测 |

## 实测发现与修复

- 空闲OCR工作器原先仍领取SQLite写锁，造成既有诊断测试读转写竞争；改为先只读探测，再在有任务时短事务领取。原失败用例复测通过，后续全量回归通过。
- 新的HTML入口最初未列入鉴权中间件精确白名单，匿名进入页面得到401；仅放行三个HTML GET，所有OCR业务API仍受保护，并补回归。
- PDF子进程原先依赖uvicorn启动cwd；固定子进程工作目录并补任意cwd的真实PDF预检/渲染检查，浏览器从项目根启动后导入成功。
- 409原先只有保留输入，补齐服务器版本对照及显式采用版本；学生/试卷归属变化不允许直接重用旧答案进行重提交。
- 正式发布后的原始材料禁止原地重跑/改写；继续改分走同一记录的显式修订，重识别通过新批次。

## 环境说明与复现

默认模拟服务：

```powershell
. .\.tools\env.ps1
python -X utf8 chemai-backend/scripts/ocr_demo.py --database qa-artifacts/ocr/new-fixture.db --port 8014
```

完全无配置人工服务：

```powershell
. .\.tools\env.ps1
python -X utf8 chemai-backend/scripts/ocr_demo.py --database qa-artifacts/ocr/new-manual.db --port 8015 --manual-only
```

两者仅允许新隔离库；恢复时需要本脚本生成的 `.ids.json` 标记、匹配模式和显式 `--resume`。验收账号 `ocr-teacher` / `OCR-QA-2026!`，均为合成数据。

设置 `OCR_QA_URL`、`OCR_QA_ASSETS` 指向模拟服务及其 `.assets` 目录；额外设置 `OCR_MANUAL_QA_URL`、`OCR_MANUAL_QA_ASSETS` 执行第5条流程，再运行 `node chemai-frontend/tests/ocr-e2e.cjs`。每次完整复现建议新建演示库，避免故意保留的历史尝试影响数量断言。

Gstack在初始化状态目录时收紧了旧 `.tools/verification` 的Windows ACL，恢复权限继承被自动审批拒绝，理由为可能扩大其他账户访问。保留该权限，未绕过拒绝修改ACL；后续材料改放独立的 `qa-artifacts/ocr`，浏览器状态另置专用目录。另观察到沙箱运行的长期SQLite服务出现磁盘I/O错误，使用本机用户权限启动的新隔离服务完成验收，未修改业务数据库引擎或业务数据来掩盖环境问题。

可复用经验：PDF子进程显式cwd、空闲调度器避免写锁、浏览器状态目录与测试材料目录分离、截图前恢复scrollY=0，以及Node测试在此Windows环境关闭进程隔离。
