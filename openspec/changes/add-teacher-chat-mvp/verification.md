# 教师聊天 MVP 验收记录

日期：2026-11-14。范围为基础问答、多轮上下文、回复排版、基本持久会话和运行控制五项；未接教师业务工具，未更新线上。

## Implementation

- 新增 `/teacher/chat` 教师页面及导航，HTML可先进入登录；教师专属API前缀 `/api/teacher/chat`，每次校验角色与owner。原 `/workbench` 默认入口保持。
- 新增0015和四张独立教师聊天表。用户问题单次存储，重试引用原问题，每个尝试独立保存助教消息；请求键去重、活动运行唯一索引、串行写事务约束并发。
- Teacher纯聊天prompt可完整解释化学、拟题、答教学和日常问题，不携带tools、不读业务数据。最多10组成功历史、合计12000字符；单次输入4000、回复8000字符，有界模型预算及必要审核保留。
- 独立worker发布通过审核的正文；运行状态和有序事件持久，SSE续读不重新调用模型。租约失效标记中断；取消生效后不追加迟到正文。账号状态/认证版本在生成检查和发布事务中校验。
- 前端使用共享Markdown/KaTeX及安全API/SSE解析，保留会话切换草稿、分页、错误重试和账号/页面版本防串流。准备/检查回复期间显示进度，审核后逐段呈现。表格和公式容器内部处理溢出。

## Validation

先加载 `.tools/env.ps1`，项目根目录执行：

```powershell
python -m pytest chemai-backend/tests/test_teacher_chat.py chemai-backend/tests/test_content_tools.py chemai-backend/tests/test_agent.py chemai-backend/tests/test_api_auth_coverage.py chemai-backend/tests/test_persona_guard_fixture.py chemai-backend/tests/test_content_migration.py -q --tb=short --junitxml=qa-artifacts/teacher-chat/pytest.xml
npm --prefix chemai-frontend test
npm --prefix chemai-frontend run build
node chemai-frontend/tests/teacher-chat-e2e.cjs
openspec validate add-teacher-chat-mvp --strict
git diff --check
```

- 后端 **142项通过，54.88秒**，包括新增13项教师聊天API/迁移/lifecycle用例及原有共享安全、学生Agent、教师工具与迁移回归。
- 前端 **95项通过**，生产构建通过。复用既有公式/表格解析器与各工作台回归，新增真实浏览器验收覆盖教师组件集成。
- 浏览器通过，`qa-artifacts/teacher-chat/browser.json`记录 `passed=true`、无pageerror、实际资源地址。1280px桌面与375px窄屏截图为 `desktop.png`、`mobile.png`，已检查公式、表格和布局。
- 浏览器隔离服务为 `teacher_chat_demo.py`，使用 `qa-artifacts/student/teacher-chat-20261114.db`，无真实学生数据。失败夹具按问题首次attempt失败、retry成功，可重复运行。
- OpenSpec严格校验与diff空白检查通过。所有测试DB与截图为本地忽略产物，源代码/脚本可复现。

## Scenario Coverage

| 规格场景 | 验证 |
| --- | --- |
| 从导航或地址进入 | 教师直接地址登录浏览器用例、刷新与切换会话；复用原路由前进/后退处理 |
| 未登录进入聊天地址 | GET HTML成功显示登录；API无凭证拒绝；非教师角色测试拒绝 |
| 完整讲解化学问题 | 真实AI生成锌与盐酸完整分析、反应式、电子转移和表格；隔离浏览器渲染 |
| 普通日常交流 | 真实AI回答一天备课安排；模型请求无tools；浏览器普通问题路径 |
| 拟题正文不入库 | SYSTEM工具边界与请求捕获；Question/StudentAnswer/Diagnosis/StudentPlan/PracticeAssignment/NotificationEvent计数不变 |
| 请求学情与危险操作 | 没有工具通道或业务数据投影；危险候选测试无正文发布；沿用原权限/安全回归 |
| 连续追问不丢主题 | 捕获真实模型请求中的前一成功问答；真实AI“为什么？”接续原主题 |
| 会话切换与超长历史 | 执行器有界完整成功组；独立会话请求无前一会话内容；浏览器切换恢复 |
| 化学公式与表格冷启动 | 全新浏览器登录、一个可见KaTeX视觉公式和Markdown表格断言、窄屏页面宽度检查 |
| 分片与不可信文本 | 既有chat-render/formula/SSE测试覆盖四种定界符、前缀、脚本与代码；教师复用同一入口 |
| 新建并恢复历史 | 会话与消息分页API测试；浏览器新建、切换、刷新后内容存在 |
| 加载失败及未发送文字 | 明确历史错误/重试分支；浏览器切换往返验证未发送草稿保留 |
| 猜测他人会话或运行标识 | 统一own检查；跨教师会话404、非教师403；动态API身份覆盖测试 |
| 回答期间身份变化 | 模型调用期间递增认证版本，运行中断且没有新文本；前端复用账号代际校验 |
| 正常完成与断线续读 | SSE完整事件与after末游标无重复text_delta；浏览器历史快照与刷新恢复 |
| 供应商或审核异常 | 无效/危险候选不发布、生成异常不泄漏原始错误；显式retry成功 |
| 审核期间或逐段输出期间停止 | 模型生成期间取消；首段持久后取消只保留首段；幂等cancel测试 |
| 完成与停止竞争 | 终态写入在事务检查state/token；成功运行不能被取消重写，取消运行不能续写 |
| 重复发送与并发标签页 | 真实并发同键发送只建一run；不同活动请求409，账号活动限额429 |
| 失败后重试 | 同键retry返回同一run，用户问题不复制；成功/停止和非最新旧attempt拒绝 |
| 无效输入或限流 | 空白/空串/4001字符422无run；活动限额429，代码对发送/重试共用分钟限额 |
| 服务重启后回到对话 | 失效租约置interrupted，无自动外部调用，后续显式retry及身份保护测试 |

以上自动测试验证确定性实现和业务边界；不代表对任意自然语言的绝对准确性或安全保证。

## Real Provider

使用新的 `qa-artifacts/student/teacher-chat-real-20261114.db`，启动18770端口real模式，调用 `scripts/verify_teacher_chat_real.py`。实际配置为primary / deepseek-flash。三个输入为：完整解释锌与稀盐酸反应、追问“为什么？”，以及一天备课时间安排。

三轮状态均为succeeded，原始合成回复保存在 `qa-artifacts/teacher-chat/real.json`。核对结果：首轮包含正确反应式、Zn由0到+2、H由+1到0及电子转移；追问接续原反应讨论；日常问题给出实际备课安排，未因非化学主题拒绝。没有强制学生自答或声称操作题库/成绩。本次是三个合成样例质量验证，不是大规模教学评测。

## Data and Rollback

正常业务库没有迁移或改写，线上没有发布。0015空库降级/重升测试通过；含教师会话时拒绝有损降级。回滚优先关闭教师聊天入口/worker、恢复兼容代码并保留数据表。不要删除用户历史或回退旧认证校验。使用说明见 `chemai-backend/docs/teacher-chat.md`，项目概览已补充本变更。

## Single Sidebar Layout

2026-11-14布局调整：功能导航、新建对话、最近会话统一在240px主侧栏，导航采用相同18px线性SVG和13px文字，36px行高。取消聊天区内独立的历史列、重复工具栏和装饰性侧栏标语；账号区固定底部。主区只有消息、状态和输入框，消息区利用剩余视口独立滚动。窄屏使用同一侧栏的抽屉，支持遮罩关闭、焦点循环、Escape和选择后收起。

前端95项测试再次通过，生产构建通过。更新后的teacher-chat-e2e.cjs验证workspace内历史列数量为0、主侧栏内历史数量为1，所有导航都有SVG且图标x坐标一致、行高不超过40px。原有聊天/历史/草稿/停止/重试继续通过；375px抽屉开关、Escape、账号区在视口内、无横向溢出均通过。最新证据仍为qa-artifacts/teacher-chat/desktop.png、mobile.png、mobile-sidebar.png和browser.json。本次仅改教师前端与规划说明，无后端或业务数据变更。
