# 学生学习空间

学生入口为 `/student/login`。使用学校建立的 Account 账号，登录默认进入首页；访问合法学生深链接时，登录后继续原任务。教师仍使用原工作台，已有家长仅使用 `/family/connect` 完成绑定与查看被授权的学习摘要。

## 页面和导航

| 页面 | 路径 | 导航归属 |
| --- | --- | --- |
| 首页 | `/student/home` | 首页 |
| 我的考试、冻结答题详情 | `/student/exams`、`/student/exams/{record_id}` | 我的 |
| 自适应练习、单题会话 | `/student/practice`、`/student/practice/sessions/{id}` | 练习 |
| 错题、三题强化 | `/student/wrong`、`/student/wrong/training/{id}` | 错题 |
| 学情报告 | `/student/report` | 我的 |
| 个人设置 | `/student/settings` | 我的 |

底部固定四栏：首页／练习／错题／我的。AI助教 `/student/chat` 从首页进入；七日计划为 `/student/report?view=plan`，本人诊断为 `?view=diagnosis`；到期复习 `/student/review` 可从错题或我的进入，`from=wrong|me` 保留归属。登录独立于六个业务页面。

学生访问旧 `/practice`、`/wrong`、`/review`、`/wrong/training/{id}`、`/diagnosis` 会进入对应规范路径；`/student/me` 映射个人设置。教师旧路径保持原有行为。路由与查询白名单见前端 `src/studentRoutes.js`；会话、题位、知识点、分页、错题展开项、计划日期、对话和考试记录可恢复。未同步答案离开时可保存草稿、放弃或继续编辑；保存失败保留本地内容。考试未完整正式确认时不返回标准答案和解析。

## 学习数据口径

本人报告仅使用本人正式确认的学习事实；教师班级接口仍保留任教权限。考试、自适应练习、复习、强化和历史练习分别展示，不混为一个成绩。

- 完全正确率以满分答案计，部分分只计入得分率；AI建议和待复核单列。
- 完成练习要求会话结束、达到目标题量且全部正式确认。草稿、提前结束不足量及仅打开任务不算完成。
- 累计与连续学习天数按 Asia/Shanghai 的正式练习／复习／强化实际完成日去重，同日多份只算一天；考试补录、聊天和改分不增加学习天数。
- 考试曲线取最近五场不同考试，每场采用本人最新完整尝试。OCR考试用实际考试时间，旧记录沿用原完成时间口径。
- 最近7天、30天按北京时间自然日，全部范围保留历史；只有同来源两期都有正式样本才比较，题量和难度可能不同。没有样本显示暂无数据。

自适应ZPD、四题型教师复核、错题与间隔复习的既有规则不变。个人计划独立保存，旧 `Student.current_plan` 只读保留。AI计划先生成草稿，学生确认后激活，替换需确认并归档原计划；正式证据变化后旧草稿激活返回409。计划只引用服务端可用的教师任务、到期复习和本人错题，点击才开始对应真实会话；重复点击继续同一会话，进度读取正式结果重算。

## API契约

所有业务API要求 `Authorization: Bearer ...`，身份来自服务端，不能传 student_id、parent_id 或角色来代替本人身份。新增请求模型拒绝额外字段。ID为正整数；计划每天1–10题、恰好七天；`request_key` 为8–100字符，同键异内容409。

| 能力 | 接口 |
| --- | --- |
| 资料、能力、首页 | GET `/api/student/me`、`/capabilities`、`/home` |
| 报告、掌握、独立考试曲线 | GET `/api/student/report?range=7d|30d|all&source=...`、`/mastery`、`/trend` |
| 考试 | GET `/api/student/exams?offset=0&limit=20`、`/exams/{id}` |
| 改密 | POST `/api/student/me/password`：current_password、new_password、confirmation；成功204 |
| 计划 | GET/POST `/api/student/plans`，GET `/{id}`，POST `/{id}/activate`、`/retry`、`/tasks/d1/start`（d1–d7） |
| 对话 | GET/POST `/api/student/conversations`，GET/PATCH/DELETE `/{id}`，POST `/{id}/messages` |
| 运行 | GET `/api/student/chat-runs/{id}/events?after=N`，POST `/{id}/cancel` |
| 照片 | POST `/api/student/attachments` multipart单文件，GET `/{id}`、`/{id}/preview`，PATCH `/{id}` |
| 学生授权 | POST `/api/student/family/invitations`，GET `/family/bindings`，DELETE `/family/bindings/{id}` |
| 已有家长 | POST `/api/family/bindings/redeem`，GET `/bindings`，DELETE `/bindings/{id}`，GET `/children/{id}/summary` |

未认证401、角色错误403、他人或失效对象404、版本或幂等冲突409、校验失败422、限流429。外部能力通过持久任务执行：请求可先返回202，随后任务真实失败并返回可读错误；不以202表示生成成功。报告、计划、会话与绑定的GET不启动学习或消费邀请。

发送消息返回 `{run_id,state,error}`。SSE使用fetch附带认证，帧包含 `id`、`event`、JSON `data`，数据含 run_id 和单调 event_id。事件为 accepted、phase、tool_call、tool_result、text_delta、navigate、error、done。客户端重连使用同一运行和 after，不重新执行工具。上游使用真正的 Chat Completions stream；短暂合并小片段后写入，不将完整回复伪装流式。单轮只选择一个服务端白名单辅导工具，不接受模型指定教师工具或身份；上下文最多最近20条消息，不查询未开放标准答案。

运行状态：pending→running→succeeded／failed／cancelled；租约过期为interrupted，需显式重试。全局最多5个、每账号最多2个运行，租约120秒；流读取60秒、总时限90秒、响应上限500000字符。网络调用期间不持写事务。停止、逻辑删除对话和账号版本变化会隔离迟到结果；已持久部分文字保留。事件读取持续复查当前身份版本。客户端断流显示重新连接，显式重试原问题会启动新请求。

附件状态 pending→review→confirmed，识别失败为failed，仍可人工填写并确认文字。仅实际JPEG/PNG，单帧、不超过5MiB及2500万像素，服务端私有存储；确认前不能加入助教上下文。学生照片不进入教师OCR批次与考试入库流程。

## 密码与家长授权

新密码12–128字符，必须提供当前密码并二次确认。改密原子递增 `Account.token_version`，所有旧窗口令牌立即失效；仅版本0的未改密账号兼容旧无ver令牌。密码与完整令牌不写入日志、审计或浏览器持久明文缓存。

学生生成六位字母数字邀请码（至少一个字母），有效10分钟；换码原子撤销旧码。仅生成响应显示一次明文，刷新不再回显；数据库存HMAC摘要。原六位数字 bind_code 保留历史但不可兑换。学生每分钟最多生成3次；兑换失败按账号5次和IP20次／分钟持久限流。已有家长登录后填写关系兑换，同码两家长只有一方成功；相同请求回执可重放，同键异内容409。

双方都能查看自身关系并解除。家长只得到当前有效绑定下的有限学习摘要；学生聊天、标准答案、教师内部备注和账号设置不开放。撤销立即影响已有家长令牌。绑定代表账号授权，不声称完成法定监护身份核验；不提供公开注册或完整家长门户。

## 配置与迁移

沿用 `.env` 中的 LLM_BASE_URL、LLM_MODEL、LLM_API_KEY 和百度OCR两项密钥；不硬编码。可配置 `STUDENT_STORAGE_DIR`，默认 `data/student-private`，已被Git忽略，不能位于前端dist。可选搜索适配器 `STUDENT_SEARCH_BASE_URL`、`STUDENT_SEARCH_API_KEY`：公开HTTPS POST `{q,limit:5}`，响应 `{items:[{title,url,snippet}]}`。最多取5项真实出处，附检索时间；拒绝危险／内网URL，不跟随服务重定向。

缺LLM、OCR或搜索会显示对应能力不可用，保留其他学习功能；不提供假回复或虚构出处。实验为AI教学说明，非实测，也不指导家庭复现危险实验。模型仍可能解释错误，应参考教师复核。

兼容迁移为 **0009**，基于0008新增学生域表及账号token_version，保留原记录、计划、数字码及active/pending绑定。开发验收只操作 `qa-artifacts/student/` 下新隔离库，没有升级正常业务库。正式部署请停服，备份一致的SQLite快照和私有附件后再执行：

```powershell
. G:\AGI\A-ChemAI-mvp\.tools\env.ps1
Set-Location G:\AGI\A-ChemAI-mvp\chemai-backend
python -m alembic upgrade head
```

`start-workbench.ps1` 会构建并迁移实际所配置的数据库，部署前同样需要备份。迁移已在空库和带历史记录库验证升级、0008降级／再升级、外键和失败回滚。降级删除新增对话／计划／审计表，正式使用后应优先前向修复。**发生正式改密后，不能回滚到忽略token_version的旧认证代码；必须保留版本校验补丁或轮换JWT密钥强制所有账号重登。**

## 隔离演示与验收

在项目根目录：

```powershell
. .\.tools\env.ps1
python chemai-backend/scripts/student_demo.py --database qa-artifacts/student/my-demo.db --port 8023
```

默认 fixture 模式，账号 `student-demo`／`teacher-demo`／`parent-demo`，合成口令 `Student-QA-2026!`。这些账号仅由隔离脚本建立，生产无默认账号。脚本拒绝业务库路径或覆盖已有文件；仅有本脚本标记的库可用 `--resume`。AI/OCR替身仅在该显式演示启动器注入，不是实际模型效果；真实模式需 `--real-providers` 并显式提供环境配置。演示HTTP响应头 `X-Student-Demo` 标明模式。

浏览器验收脚本为前端 tests/student-journeys-e2e.cjs、student-recovery-e2e.cjs、student-e2e.cjs、student-navigation-e2e.cjs（按此顺序共享同一新合成库），通过 `STUDENT_QA_URL` 指定相应隔离服务；使用本项目已安装Playwright。部分脚本会修改合成密码，应给每轮测试建立新库。照片夹具通过STUDENT_QA_ASSETS指定所建库的.assets目录。student-e2e会将学生口令改为Changed-QA-2026!，最后的导航验收默认使用该口令，也可用STUDENT_QA_PASSWORD覆盖。

结果、截图和真实供应商检查放在本地忽略目录 `qa-artifacts/student/`；提交用验收摘要见 OpenSpec 变更内 verification.md。真实LLM流与七日计划结构已联调；当前百度OCR及搜索未配置，仅验证夹具、缺配置和边界，不代表真实识别或搜索效果。
