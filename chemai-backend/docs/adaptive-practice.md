# 自适应练习

学生打开 `/practice`，可开始教师布置的任务，或选择当前任教教师自主练习。页面一次展示一道题，支持草稿保存、已同步内容刷新恢复、逐题提交和结果回看。未同步文字离开时提醒；网络失败保留输入。教师打开 `/practice/manage`，选择最多5名任教学生、知识点和允许题型，预览后确认发布；支持按班级、学生、状态筛选和待复核队列。

所有题目每题10分，默认10题，可选1–20题。知识点显式范围是选题上限；范围内优先全历史错误标签频次Top3，诊断补充，同组按本次覆盖量轮换。学生有历史错题时表单预填薄弱点；未考察知识点不冒充0%掌握率。只读取负责教师范围的本人考试和练习记录，不跨教师泄漏作答。

ZPD实时使用最近30条已确认作答：正确率<40%为easy，40%–70%（含）为medium，>70%为hard；无历史为medium。concept在基础档位下降一级；reading强调条件核对，旧expression强调规范书写，calculation强调过程和运算，forgetting强调知识提取。没有证据或并列显示未知。正确率窗口有平滑作用，单次答对/答错不保证立即跨档；正式结果回写后下一题重新计算，不追改已展示题目。competition不自动选择。

系统优先通过AI生成题目，使用负责教师拥有的合规题库提供参考。生成失败可用范围内题库兜底，邻近难度补位会说明；只读分享不授予向学生分发权限。生成passed可交付，warning须教师核对题干、答案、解析并明确确认，blocked不可绕过。无可用题时显示真实等待/失败，支持显式重试或主动结束，不虚构成功。

教师拒绝草稿后，点击重试会读取同一练习会话、同一任务及当前负责教师最近一次拒绝理由，作为下一次生成的化学纠错依据；不会混入其他任务意见，也不向学生展示内部审核理由。历史已记录的拒绝理由同样可用，无需重新建任务。模型仍可能出错，带条件或复杂表达式的配平审核覆盖有限，重新生成不代表已通过审核，必须继续核对题干、答案和解析。

每次出题另提供当前会话已交付题干（最多20条，每条前1000字），不附带学生作答或旧题答案；因重复被拦截后重试还会带上重复错误提示，要求改变情境或设问。参考题不应照抄。交付前的重复题干检查继续保留：提示上下文不保证模型绝不重复，也不代表完整语义去重。历史重复失败任务可直接重试，不需要删除已完成题目或重建练习。

支持单选、填空、计算、实验四类。单选由服务端按快照标准答案即时判分，其余三类由AI给建议分并由负责教师最终确认。教师未确认前可继续作答，该结果不计入正式成绩或难度；教师可在AI失败或运行中直接评分。已提交答案不可由学生覆盖。教师可改主观题分数，需预期版本及内部说明；内部说明对学生隐藏，可另填教学反馈。反馈经化学审核，错误的学生方程式作为证据保存，不当成系统断言拦截。

每次正式结果及改分更新 `knowledge_mastery` 的知识点样本数、正确数、掌握率和最近作答时间。满分视为正确，部分得分仍保留分值但归为需巩固；pending不视为错误。错题通过逐答案贡献归集，改分只撤销本次贡献，保留考试历史、笔记和复习引用。完成统计每会话只累计一次。练习不重写原考试结果、诊断画像或教师override。

## 启动和迁移

代码新增迁移0005。先停服备份正常SQLite数据库，再运行根目录 `./start-workbench.ps1`；该脚本会构建前端、迁移至head并启动。直接uvicorn不自动读取 `.env`。需要JWT_SECRET_KEY，真实AI沿用LLM_API_KEY/LLM_BASE_URL/LLM_MODEL；未配置时显示人工处理或题库兜底。

0005新增练习及掌握模型表、WrongBook练习来源/历史基线及兼容计数约束，不改0001–0004。有新练习/审计/掌握数据时拒绝有损降级，回滚使用升级前备份和匹配应用版本。提案及实现验证均未迁移正常业务库。

## 隔离演示

```powershell
. .\.tools\env.ps1
python chemai-backend/scripts/practice_demo.py --database .tools/verification/practice-new.db --port 8003
```

只允许尚不存在的隔离数据库。账号 `practice-teacher` / `practice-student`，仅演示密码 `Practice-QA-2026!`。默认禁用真实模型，使用合规题库验证兜底与人工评分；`--real-ai`显式启用当前进程已配置模型。只监听127.0.0.1，演示账户不得用于业务库。

## API

前缀 `/api/practice`，Bearer JWT。未认证401，角色无权403，对象越权404，状态或版本冲突409，非法输入422。列表offset/limit，limit上限100；前端20项分页。GET不抽题、不触发模型。

| 路径 | 方法和用途 |
| --- | --- |
| `/contexts` | GET 当前教师/学生范围、题型、可用和薄弱知识点 |
| `/assignments/preview`、`/assignments` | POST 预览、确认发布；request_key幂等，同键不同参数409 |
| `/assignments`、`/assignments/{id}` | GET 当前有权任务与进度 |
| `/assignments/{id}/start` | POST 学生创建或恢复唯一会话 |
| `/sessions` | POST 自主开始；GET 筛选分页历史（state/student_id/class_id） |
| `/sessions/{id}`、`/sessions/{id}/report` | GET 按身份投影的题目、结果、任务状态 |
| `/sessions/{id}/next`、`/sessions/{id}/finish` | POST 下一题/结束，expected_revision |
| `/items/{id}/draft` | PUT answer/process/expected_revision，返回draft_revision |
| `/items/{id}/submit` | POST answer/process/request_key/expected_revision/draft_revision |
| `/reviews` | GET 教师待批改/待新题审核队列，支持筛选分页 |
| `/answers/{id}/review` | PUT score/reason/feedback/expected_revision；可确认或修订 |
| `/reviews/history/{answer_id}` | GET 负责教师分页审计历史 |
| `/jobs/{id}/approve` | POST confirm=true/reason，教师明确确认warning生成题 |
| `/jobs/{id}/retry` | POST 重试失败任务；批改仅教师可重试，正式成绩不重跑 |
| `/mastery/{student_id}`、`/effect/{student_id}` | GET 知识掌握和最近两次练习对比；学生须选择合法teacher_id |

题目标准答案、解析、AI内部数据在提交前不向学生返回。题目被blocked、撤回或任教失效时限制交付，仍保留记录以供有权教师审计。已交付到客户端的旧内容无法远程收回。

## 任务和模型边界

生成与批改共享练习worker，每实例2个模型并发、每批查询10条；45秒请求超时，180秒租约，网络错误总共3次尝试，间隔5/30秒；无配置/非法输出转人工。任务持久化、浏览器关闭不影响，重启回收过期租约；教师先确认后迟到AI不能覆盖。单进程部署，增加实例前需配置总并发预算。

模型请求使用JSON对象输出并做严格服务端校验，不修补非法分数。当前官方DeepSeek新模型默认思考模式，为避免预算用尽导致空/截断JSON，对官方域名的deepseek-flash/deepseek-v4-pro显式关闭思考；其他兼容服务不携带该专属字段。接口依据见 [JSON输出](https://api-docs.deepseek.com/guides/json_mode/) 和 [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)。不支持JSON模式的提供方会走现有失败/题库兜底流程。
