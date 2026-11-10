# 家长端与站内通知验收

## 范围与实现映射

本次按 2026-11-09／10 会话确认完整实施原家长规划，并增加有效邀请码注册、正式考试通知、学生到期提醒和教师任教班级公告。仅站内渠道。32／22 号旧设计中的匿名家长 API、长期客户端绑定码和额外管理员角色未引入；认证沿用当前三角色及 token_version，前端沿用已确认 Vue3。

| 能力 | 实现 | 验证入口 |
|---|---|---|
| parent-portal | ParentApp、parentRoutes、parent_registration、parent_access；现有 family API 增加授权代次 | test_parent 注册／角色／多子女／解绑重绑；parent-e2e |
| parent-learning-reports | parent_evidence、parent_reports、ParentLearning；冻结版本及依据修订 | 正式来源／部分分／无记录／失败／旧响应／跨周比较测试；真实供应商检查 |
| parent-learning-assistant | parent_assistant、parent_runtime、ParentChat；私有持久 SSE | 同孩子不同家长、流中撤销、token 撤销、重放、分页、预算测试；浏览器历史刷新 |
| parent-notifications | learning_notifications、NotificationCenter；版本已读与当前授权过滤 | 改分、旧已读竞态、越权、撤销、转班测试；浏览器收件箱 |
| parent-notification-delivery | parent_events、parent_worker、事务 outbox、租约、有限重试 | 回滚、并发、写后恢复、最终失败、操作员重试审计、练习发布及计划启用测试 |
| learning-notifications | 学生 messages 二级页、TeacherAnnouncements、每日到期扫描 | 班级范围、公告幂等、到期合并、完成后剩余数、浏览器两角色收件箱 |

迁移为 0010；旧迁移未改写。旧版本迁移测试改用冻结的旧表列构造数据，防止用新版 ORM 列写入旧结构。新迁移验证升级／降级／再升级与全部旧表数据保持、外键、命名约束及 Alembic 元数据一致。

通知观察器只暂存弱引用并在 after_flush 保存标识，避免持有业务对象改变原诊断 Numeric 指纹；不会在业务写事务内进行外部模型调用。补充集成测试发现并修复临时 PracticeRecipient 释放导致的漏通知，验证真实发布及实际启用后两位家长各收到一次。

## 自动与浏览器证据

- 后端新增 `tests/test_parent.py`；既有学生、诊断、预警、OCR、练习、复习及授权测试保留。最终全量结果为 **649 通过、1 跳过**（333.38 秒），机器记录见 `qa-artifacts/parent/backend-final.xml`。
- 前端 `node --test --test-concurrency=1 tests/*.test.js`：66 项通过，包含 5 项新增家长路由、SSE 序号、活跃心跳、显式已读及迟到响应测试。
- `npm --prefix chemai-frontend run build`：生产构建通过。
- `tests/parent-e2e.cjs` 只允许带 X-Parent-Demo=fixture 的隔离服务。截图及 result.json 位于 `qa-artifacts/parent/browser/`，覆盖 375／430／900／1280、登录注册、跨校子女、迟到响应、周报、助教刷新、消息已读、公告、复习跳转及撤销授权。最终 **9 组流程通过、pageerror 为 0**，包括 AI 失败统计保留／显式重试、取消回复状态。
- 真实供应商验证单独执行 `scripts/parent_provider_check.py`，只发送固定合成汇总：周报 JSON 结构及长度通过（123 字符），助教 106 个增量片段、159 字符；首次增量约 4.875 秒，总约 5.469 秒。结果文件 `qa-artifacts/parent/real-provider.json`。这是单次协议验证，不是性能承诺或全部自然语言正确性的证明；不与浏览器夹具混称。
- 数值校验另测拦截无依据的“99%”等显式事实，AI 语义仍通过提示边界、证据隔离及建议标签约束。

## 运维与数据边界

`scripts/parent_ops.py` 提供只读分类状态及最终失败投递的显式重试；测试验证旁路审计记录、原授权撤销后不能复活。无匿名管理端点。秘密仍只来自后端 .env，日志不打印模型凭证、邀请原码或私密正文。

正常业务库未自动迁移；所有开发数据库为临时库或 qa-artifacts/parent 合成库。真实供应商验证不读取业务学生记录。外部通知未发送。部署说明、停服备份、数据库降级会损失新增数据的范围，以及旧绑定代码回滚后再升级的 epoch／令牌处理，见 `chemai-backend/docs/parent-portal.md`。

实现与验收文档随本次代码提交；OpenSpec 暂未归档。
