# 间隔复习与错题强化验收

验收日期：2026-11-08。变更：`add-spaced-review-and-wrong-question-training`。

## 最终规则

按用户最新确认，替代提案初版的“两次正确升一级”：新错题立即可复习，首次复习正确后1天，后续正确向3/7/14/30天推进；错误回退一档并清零连续正确，连续3次正式满分提前结束，进入已掌握历史。默认3道变式全正式满分自动掌握；保留手动掌握和来源区分。全部计划与历史持久化。

## 验证结果

| 检查 | 实际结果 |
|---|---|
| 后端全量 `python -m pytest tests -q --tb=short` | 486通过、1跳过；跳过项为需显式开启的真实模型测试 |
| 后续补充复习专项 `python -m pytest tests/test_spaced_review.py -q` | 25通过，包含全量运行后新增的提前结束空作答释放与拒绝有损降级用例 |
| 前端 `node --test --test-isolation=none chemai-frontend/tests/*.test.js` | 30通过 |
| `npm --prefix chemai-frontend run build` | 最终构建通过 |
| Chromium真实浏览器 `tests/review-e2e.cjs` | 完整闭环通过，桌面1280px、移动375px无横向溢出、无pageerror |
| OpenSpec `validate ... --strict` | 通过 |
| `git diff --check` | 无空白错误；Git仅提示工作区LF将按配置转换CRLF |

后端有一条既有Starlette/AnyIO弃用警告，不影响断言。正常业务库未打开执行迁移，所有测试使用临时SQLite或 `.tools/verification` 下的新合成演示库。

## 能力覆盖

以下为三个能力的15条需求、32个场景的主要验证映射；通用四题型、模型任务租约、取消旧模型结果、知识聚合及默认鉴权同时经过原有practice/diagnosis/auth回归。

| 能力需求 | 主要证据 |
|---|---|
| 错题正式错误归集与历史兼容 | `test_exam_sync_idempotent_and_correction`、`test_wrong_contributions_preserve_exam_history`、`test_populated_migration_preserves_history` |
| 错题列表与详情 | 浏览器错题展开/筛选历史；前端`notebook hides detail...`与`late filter response...`；原题快照及最近有效来源查询 |
| 手动掌握及再次出错 | `test_review_error_and_manual_pending_do_not_reopen`、`test_reinforcement_three_full_scores_and_new_cycle` |
| 改分修正与来源追踪 | `test_subjective_training_regrade_and_manual_source`三题型、`test_exam_sync_idempotent_and_correction` |
| 对象权限及可用性 | `test_notebook_permissions_blocked_and_summary`、`test_immutable_events_and_teacher_reject`、原practice跨校/分享/任教撤销测试 |
| 新错题即时计划 | `wrong_choice`集成建错题和到期断言、迁移补建、考试幂等同步 |
| 固定排期与三连对结束 | `test_transition_table`七组边界；`test_three_due_correct_hide_answers_and_history` |
| 到期中心和站内角标 | 浏览器复习结果与导航；`test_notebook_permissions_blocked_and_summary`、`test_subjective_review_pending_manual_and_regrade` |
| 逐题复习与正式判分 | 浏览器答案隐藏/草稿恢复/提交解析；`test_subjective_review_pending_manual_and_regrade` |
| 并发幂等与历史更正 | `test_concurrent_start_and_rollback`、`test_review_replay_uses_original_time_and_preserves_later_manual`、`test_abandoned_review_releases_plan_without_advancing` |
| 三道同知识点同难度变式 | `test_reinforcement_three_full_scores_and_new_cycle`、`test_variant_duplicate_rejected`、四题型prompt/结构验证 |
| 审核和失败处理 | 浏览器教师确认warning；`test_immutable_events_and_teacher_reject`、`test_training_failure_never_falls_back_to_original`；原practice网络重试/blocked用例 |
| 持久逐题训练及复核 | 三种主观题的`test_subjective_training_regrade_and_manual_source`，使用独立Session/worker回读；原practice重启租约与草稿恢复回归 |
| 全部正式判对后掌握 | 四题型全对集成；浏览器3/3结果与已掌握历史；pending状态不提前授予 |
| 训练改分及知识同步 | `test_subjective_training_regrade_and_manual_source`先达标、撤销、manual后再次改分；原practice贡献去重及诊断覆盖保留 |

## 浏览器证据

- `evidence/review-result.png`：原题提交后正式结果、连续正确与下次日期。
- `evidence/training-mastered.png`：3道变式正式全对、来源错题自动掌握。
- `evidence/wrong-mastered-mobile.png`：375px移动端已掌握历史与强化达标来源。

浏览器仅连接 `scripts/review_demo.py` 的合成数据库，使用确定性模型替身验证交互和审核。此次未调用真实LLM服务；正式应用的生成/批改继续复用现有兼容Chat Completions配置。复杂化学语义及“是否真正同构变式”不能只靠指纹完全验证，保留现有规则审核与教师把关，不声称已验证模型质量或10秒生成SLA。

## 数据与回滚

0006向前升级、旧时间/计数/JSON保留、模型与数据库元数据一致、空库往返升级已验证。新增事件只允许追加；新复习事件或非adaptive会话存在时拒绝有损降级。正常部署须先停服备份、应用0006再启动；优先备份恢复回滚，并导出升级后学习记录。说明见 `chemai-backend/docs/spaced-review.md`。
