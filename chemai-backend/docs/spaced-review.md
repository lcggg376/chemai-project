# 间隔复习与错题强化

学生入口为 `/wrong`（错题本）与 `/review`（到期复习中心）；教师仍使用 `/practice/manage` 审核变式题与正式批改。核心调度在 `app/services/spaced_review.py`，固定变式在 `app/services/wrong_question_training.py`。

## 复习规则

- 练习的正式非满分结果自动进入错题本并立即可复习；考试结果通过既有完成/重诊断操作同步。草稿、AI建议和待复核成绩不算正式错误。
- 新计划首次复习答对后1天复习，后续每次正确将间隔推进为3、7、14、30天，上限30天。答错回退一档（最低1天）并清零连续正确。
- 连续3次正式满分即提前结束本轮，不必走完所有间隔；移至“已掌握历史”，保留错误次数及作答记录。以后出现新的正式错误会开启新轮。
- 每次等待从正式确认时间计算，超期不会消失；全部时间按北京时间显示。教师改分保留原确认时间，不再新增一次复习。
- 站内导航角标显示当前可作答到期数；待复核和不可用题单独提示。不发送站外提醒或家长推送。

## 学生操作

在复习中心选择“遮住答案重新作答”，每次仅显示一道题，提交后对比标准答案和解析。草稿可保存，刷新后点击继续恢复。单选自动判分，填空、计算、实验题由AI建议后交给负责教师确认；没有AI配置时教师仍可直接批改。

错题本默认显示“待巩固”，支持知识点筛选、展开作答与解析。选择“做3道变式题”会建立持久训练：同原题知识点、难度及题型，逐题生成、审核、作答；同一会话3道不同变式全部正式满分才自动掌握来源题。warning题等待教师审核，blocked禁止交付。生成失败显示原因和重试入口，不使用普通题库或原题冒充变式。

“标记已掌握”只结束当前计划，来源显示“手动标记”，不修改分数、历史错误次数或知识正确样本。学生只能操作本人错题，教师仅处理当前任教和题目负责范围，家长不能查看详细错题。

## API

所有API需要JWT；错误参数422，越权403/404，版本或请求标识冲突409。写操作需要 `request_key`（8–100字符）和 `expected_revision`；重试同一操作使用原key和原参数。

| 方法与路径 | 行为 |
|---|---|
| GET `/api/wrong-questions` | 默认未掌握；`mastered=true`为掌握历史，可选`knowledge_point`、`offset`、`limit`；全量统计不随筛选改变 |
| GET `/api/wrong-questions/{wrong_id}` | 详情、计划版本、掌握来源及训练历史 |
| POST `/api/wrong-questions/{wrong_id}/master` | 手动掌握 |
| POST `/api/wrong-questions/{wrong_id}/training` | 202创建/恢复3题训练，返回practice session |
| GET `/api/review/summary` | 可作答到期、今日正式完成、已掌握和不可用数 |
| GET `/api/review/due` | 到期计划摘要，不含答案/解析，含草稿/待复核会话引用 |
| POST `/api/review/plans/{plan_id}/start` | 创建/恢复到期单题会话；未到期409 |
| GET `/api/review/plans/{plan_id}/history` | 追加事件、成绩修订与推导的前后档位，以及旧JSON历史 |
| 既有 `/api/practice` | 草稿、提交、会话、模型任务、教师审核和正式批改；mode为adaptive/review/reinforcement |
| POST `/api/practice/jobs/{job_id}/reject` | 教师拒绝warning草稿；`confirm=false`及原因，随后可重新生成 |

GET不触发模型、补建计划或推进排期。原有learning-summary字段保持兼容。历史条目因所有错误被改分撤销时保留审计，来源correction，不计有效错题与学生掌握统计。

## 数据升级与回滚

迁移 `0006` 接 `0005`，原迁移不变。新增练习mode、复习轮次/版本/基线、追加事件、到期作答/变式关联与考试错误贡献表；旧ReviewEntry JSON格式保持不变。既有计划保留时间、计数及历史；未掌握旧错题无计划时补建立即到期计划，旧掌握补5级完成；已完成考试的错误按题目满分回填，避免双计历史贡献。

正常业务库未由开发验收自动升级。实际部署先停服并备份数据库（包含正在使用的SQLite WAL状态，推荐停服后的完整SQLite备份），在后端加载项目便携环境后执行 `python -m alembic upgrade head`，再启动服务。升级后核对错题数、错误次数、已有计划日期、旧JSON历史与已完成考试记录。

有新复习事件或非adaptive会话时迁移拒绝有损降级。回滚优先恢复停服备份与匹配代码；先导出升级后学习记录，不能通过直接删表回滚。

## 隔离验收

后端：`python -m pytest tests -q`。前端在项目根加载 `. .\.tools\env.ps1` 后执行 `node --test --test-isolation=none chemai-frontend/tests/*.test.js` 与 `npm --prefix chemai-frontend run build`。

浏览器演示脚本仅允许创建 `.tools/verification` 下**不存在**的新库：

```powershell
chemai-backend/.venv/Scripts/python.exe chemai-backend/scripts/review_demo.py --database .tools/verification/review-demo-new.db --port 8007
```

演示学生/教师为 `practice-student`、`practice-teacher`，密码 `Practice-QA-2026!`，均为隔离的合成账号。`review_demo.py`注入确定性模型替身用于UI验收，不能作为生产启动方式，也不代表真实模型质量验证；正式应用继续通过既有LLM配置调用实际服务。浏览器脚本 `chemai-frontend/tests/review-e2e.cjs` 默认8004端口，可设置 `REVIEW_QA_URL` 指向演示端口。
