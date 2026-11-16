# 教师基础聊天 MVP

教师在原工作空间点击“AI聊天”，或访问 `/teacher/chat`。支持化学完整解题、教学建议、普通日常交流和连续追问；会话创建、切换、分页与历史消息由服务器保存。正文可拟题但不会入库，也不接入27项教师工具、学情查询、OCR或发布操作。

输入最多4000字符，Ctrl+Enter发送。每会话至多一个活动回答，每账号至多两个，每分钟12次新回答（含重试）。生成及审核期间显示状态，审核通过后正文分段发布。点击停止在服务器结束运行，已发布文字保留并标注未完成。显式重试仅适用于最新问题的失败/异常中断尝试；网络重连只续读，不重新生成。新建/切换保留当前账号会话草稿，退出清理，未发送草稿不保证刷新保存。

API前缀 `/api/teacher/chat`：`GET/POST conversations`，`GET conversations/{id}`，`POST conversations/{id}/messages`，`GET runs/{id}`，`GET runs/{id}/events`，`POST runs/{id}/cancel`及`POST runs/{id}/retry`。创建、发送、重试使用request_key。全部API均校验教师身份和owner；HTML入口公开用于显示登录，不能据此读取聊天。SSE支持after/Last-Event-ID，使用Bearer认证及序号去重。

新增0015迁移创建独立教师会话、消息、运行与事件表。部署前另行备份并迁移目标库；本次仅操作隔离库。已有教师聊天数据时拒绝有损downgrade，回滚保留表、关闭入口/worker并恢复兼容代码，不删除会话。未修改旧业务数据和0014迁移。

应用工厂参数 `teacher_chat_worker` 可显式控制worker：正常应用默认启用；外部注入测试engine默认关闭，集成夹具显式开启。worker有有界租约并恢复失效运行为interrupted，不自动付费重跑。模型配置沿用后端.env/进程环境中的既有LLM配置，未配置或审核失败会明确报错；不伪造结果。

本地合成演示（项目根目录，先加载 `.tools/env.ps1`）：

```powershell
python chemai-backend/scripts/teacher_chat_demo.py --database qa-artifacts/student/teacher-chat-demo.db --port 18769
```

加 `--real-providers` 才调用真实供应商。数据库必须是qa-artifacts/student下的新文件，已有同模式夹具可用`--resume`；测试账号teacher-demo，初始口令Student-QA-2026!。这些账号仅在隔离演示存在。前端须先构建。

验收记录见 `openspec/changes/add-teacher-chat-mvp/verification.md`；浏览器脚本为 `chemai-frontend/tests/teacher-chat-e2e.cjs`，真实合成请求脚本为 `scripts/verify_teacher_chat_real.py`。

界面采用一个主侧栏：上部为紧凑功能导航，下部为新建/最近对话，底部为当前账号。主聊天区域不另开历史栏。窄屏左上角导航按钮可展开同一侧栏，支持Escape关闭和选择后收起。
