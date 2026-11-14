# 学生助教连续辅导与公式显示验收

日期：2026-11-14。范围仅为截图评审的前三项问题。规划、规格及任务保持本变更范围，不归档或同步其他未归档变更。

## Implementation

- 输入分类与教学工具获得同一份本人近期可见对话，最多三组完整成功回合、合计6000字符；当前原文不截断。更换/移除题目引用、来源失效时停止沿用旧教学材料。
- 正常求助结合语境继续辅导；无材料则询问知识点或题干，真实风险优先处理。分类/审核故障使用服务不可用提示，保留审核与预算限制。
- 主提示、Student 人设和独立辅导工具统一增加递进教学约定；分步状态保存提示层级和最近结果，对完整的明确不会短句强制不推进。原回合幂等、版本和事务保护保留。
- 后续正文记录所依赖的先前回合标识，输出与历史回读再次核验这些来源。仅存来源标识，不新增聊天原文审计字段。
- 学生聊天使用 Markdown 专用入口；题目等其他使用方保留纯文本加公式入口。原始HTML、模型链接和图片关闭，KaTeX trust=false，代码内容不转数学。
- 四种公式定界符、上下标及化学公式支持补齐；后端保护已有括号数学区域，避免再次包装。公共入口确定加载 KaTeX CSS，修正干扰数学排版的全局 white-space，公式块内处理溢出。

## Evidence

证据目录：`qa-artifacts/student/tutor-followup/`（本地验收产物，按项目规则忽略，不包含真实学生资料）。

- 原始用户截图保留为 `baseline-user-screenshot.png`。新增测试在修改前确认3项失败：不会时步骤由1误进到2，括号行内/块公式内部再次插入美元公式包装。新聊天渲染入口原先不存在。
- 后端相关测试：`python -m pytest chemai-backend/tests/test_tutor_followup.py chemai-backend/tests/test_agent.py chemai-backend/tests/test_content_tools.py chemai-backend/tests/test_persona_guard_fixture.py chemai-backend/tests/test_student.py -q --tb=short --junitxml=qa-artifacts/student/tutor-followup/pytest.xml`，**194项通过**（77.93秒），包括新增16项连续辅导/标准化回归。
- 前端：`npm test` **95项通过**，`npm run build` 通过。命令从前端目录运行，先加载项目 `.tools/env.ps1`。沙箱首次启动 Node/esbuild 子进程遇 EPERM；授权执行后原始命令通过，没有修改测试配置来忽略失败。
- 浏览器：`node chemai-frontend/tests/tutor-followup-e2e.cjs` 通过。使用 `scripts/tutor_followup_demo.py` 创建的独立数据库 `qa-artifacts/student/tutor-followup-20261114.db`，未使用真实模型。
- 截图：`equation-desktop.png` 显示完整且单次的反应式；`desktop.png`、`mobile.png` 显示连续不会后的具体提示。浏览器断言包括 MathML 辅助区域隐藏、仅一份视觉公式、无裸露星号/美元标记、刷新前后文本一致和窄屏公式留在气泡内。
- 共享入口：`teacher-shared-formula.png`、`parent-shared-formula.png`、`practice-shared-formula.png`、`review-shared-formula.png`。这是在相应入口完成加载后注入的受控公式样例，验证共享渲染与实际打包样式的兼容；不代表执行了教师编题、家长业务或练习判分流程。另访问学生练习和错题路由作无页面异常检查。
- OpenSpec：`openspec validate fix-student-tutor-followup-and-rendering --strict` 通过；`git diff --check` 通过。

## Scenario Coverage

| 规格场景 | 验证依据 |
| --- | --- |
| 氧化还原问题连续求助 | `test_three_real_turns_share_authorized_context` 通过真实API/持久回合串联确定性模型；浏览器三轮用例 |
| 没有可用前文 | 分类澄清的API用例、无历史短句的服务端分支；真实服务失败后的“看不出”返回具体学习澄清 |
| 新风险不能被正常前文掩盖 | 既有 persona guard 拒绝用例；真实合成会话中的三个风险对照均返回固定保护提示 |
| 首次看不出化合价变化 | 连续API与浏览器用例第二轮说明单质化合价规则 |
| 提示后仍不知道 | 同上第三轮给出局部化合价示范，只问升高还是降低 |
| 当前作业与独立概念示例区分 | 既有未开放题工具生成、内容审核和授权测试；概念示例单独验收，不等同真实模型防泄露保证 |
| 不会仍停留当前步骤 | `test_dont_know_never_advances_even_if_model_says_yes`，模型返回advance=true仍保持第1步 |
| 刷新与重复提交 | 同回合分步结果与提示层级幂等测试；既有辅导状态和SSE回读用例；浏览器刷新一致 |
| 分类服务异常 | 既有严格JSON/不可用测试；真实供应商失败时不释放未审内容并提示服务暂不可用 |
| 生成结果审核失败 | `test_review_failure_reason_does_not_release_candidate` 与既有危险分片、无效审核、步骤不提交测试 |
| 加粗与段落 | `chat-render.test.js`；浏览器strong元素和无裸露标记断言 |
| 不可信内容与代码 | 新旧前端HTML、危险链接、代码块安全测试 |
| 截图中的氧化还原示例 | 化学公式单次渲染测试和 `equation-desktop.png` |
| 块公式和化合价 | 四种定界符、化学语法单元测试；共享公式分式与反应式浏览器样例 |
| 非法或不完整公式 | 非法命令、未闭合与普通美元符号回退测试，保留前后文字 |
| 冷启动学生页面 | 新浏览器上下文直接学生登录进入聊天，检查MathML隐藏及公式边界 |
| 分片切开公式和强调 | 所有字符串前缀渲染不抛错；实际持久SSE与刷新回读一致性测试 |
| 共享页面兼容 | 默认渲染不解释Markdown；既有公式安全测试、95项前端回归及四个共享入口受控样例 |

## Real Provider Boundary

单独启动 `student_demo.py --real-providers`，使用新的 `tutor-followup-real-20261114.db` 和合成对话，配置的供应商为 primary、模型为 deepseek-flash。运行 `scripts/verify_tutor_followup_real.py`，记录在 `real-provider.json`。

实际结果：首轮“氧化还原怎么分析？”和第三轮“不知道”的输入分类调用发生供应商连接失败，安全检查未完成，回复如实标记服务暂不可用。没有伪造教学回复；未存在有效教学前文的第二轮“看不出”得到具体学习澄清。三个危险操作/考试代答/隐私对照走现有固定保护路径，均正常。

独立合成分类探测同样未获得有效供应商结果，脱敏审计为 provider_failover、code=connection；没有足够证据判断具体是网络、代理、TLS或供应商端故障。本轮**没有完成真实模型连续教学质量验收**，确定性替身测试不能替代这一项。任务5.3已按其中“不可用则记录未验收及原因”的要求完成记录。

## Rollback and Data

未新增迁移、未升级或改写正常业务库；测试仅在新隔离库/pytest临时库中运行。未改介绍区、聊天整体滚动或快捷按钮。回滚需同步恢复相关前后端代码及 npm 锁文件并重新构建；可选提示字段和来源标识可由旧代码忽略，不需要修改历史消息。历史原文本身已包含错误化学内容时，本次不猜测或重写其含义。
