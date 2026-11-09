# 教师学情面板与预警

教师登录 `/dashboard` 查看本人当前化学任教班级。汇总入口为 `GET /api/dashboard/`；`/warnings` 提供预警筛选、依据、处理/忽略及历史。学生、家长无教师面板权限，题库分享不授予作答数据权限。

## 数据口径

- 概况包括当前班级人数、不同正式考试场次、去重关注人数及最近考试百分制平均分。数据覆盖当前班级名单和当前教师可见证据，并不还原历史学籍。
- 考试、自适应练习、间隔复习、强化训练和历史练习分别统计；待复核结果不计为正式成绩。进行中练习的已确认题可进入逐题统计，整次预警须完整确认。
- 知识点得分率＝相关正式题总得分／总满分。满分才计为完全答对，部分得分仍贡献得分率；重复知识点标签去重。热力图的未覆盖与0%分开显示，点击学生可下钻。
- 趋势只展示最近5场不同正式考试，每名学生每场采用最新完成尝试；班级得分率按学生等权平均，再乘100显示。不同试卷难度未校准。逐题学习量保留所有真实重考尝试。
- 改分更新原作答贡献，不增加题量；教师迟到复核不改变学生原提交时间。读取面板不调用模型，不生成练习，也不更新知识掌握或复习计划。
- 四类有效诊断按本教师可见且指纹有效的证据统计，人工覆盖需匹配教师和当前修订；旧三维画像单列，不将表达障碍映射为计算或遗忘。

## 四类预警

| 类型 | 条件 | 级别 |
|---|---|---|
| 连续未作答 | 最近真实提交距今满72小时，从未作答从建档算；登录和草稿不算作答，已提交待复核算活动 | 警告 |
| 成绩下滑 | 最近两场不同正式考试得分率相对下降≥10%／≥20%；前次0分或不足两场不触发 | 警告／紧急 |
| 高错题率 | 最近一次非空完整正式考试或练习，非满分题占比≥50%／≥70%；无最低题量，单题答错可触发 | 提示／警告 |
| 连续低分 | 最近两场不同正式考试得分率都严格低于60%；满60%不触发 | 警告 |

连续低分在面板读取时直接高亮，不等待日检，也不因教师处理预警而隐藏仍成立的成绩条件。其他预警通过每天00:00 UTC（北京时间08:00）自动检查或教师手动检查生成。

仅在同教师接收范围内对同学生同类型的pending去重。处理或忽略后，下一次独立检查条件仍成立即可重报，无7天冷却期；同一检查故障恢复不会重复创建已处理的本轮发现。改分使条件解除时保留原快照并标明当前依据已不满足，仍等待教师确认。角标统计当前可访问的pending；角标刷新不执行规则检测。

任务持久化、租约领取和逐规则结果支持恢复。停机恢复只补查当日，不重放每个历史日；超过自动重试次数后可在页面恢复失败检查。页面分别展示最近成功时间和最近任务状态，不承诺5分钟发现。

## API

所有接口需要Bearer认证。分析接口位于 `/api/dashboard`：根入口、`/classes`、`/class/{id}`、`/class/{id}/trend`、`/class/{id}/knowledge`、`/class/{id}/heatmap`、`/class/{id}/student/{sid}` 及其 `/activities`。知识点和热力图支持offset/limit，活动使用next_cursor。

预警接口位于 `/api/warning`：根列表（status/type/level/class_id）、`/pending`、`/summary`、`/class/{id}/summary`、`/student/{sid}`、`/{warning_id}`详情、`PUT /{warning_id}/process`、`POST /check`、`GET /check/{run_id}`、`POST /check/{run_id}/retry`。

手动检查传 `{class_id: 可选班级编号, request_key: 唯一请求键}`；省略班级则检查全部当前授权范围。处理传 `{action: "processed"或"ignored", note: 可选备注, expected_revision: 当前版本, request_key: 唯一请求键}`。相同请求重试幂等，版本冲突409需读取最新版本后核对；失效对象404、错误角色403、无凭证401、非法参数422。

Chart.js 4.5.1作为锁定npm依赖打包，按需注册柱状、环形和折线组件，图表切换和卸载释放实例；提供等价表格。实现依据为[Chart.js官方集成文档](https://www.chartjs.org/docs/latest/getting-started/integration.html)。

## 部署、迁移及回滚

本轮不自动升级正常业务库。正常启动前停服，备份SQLite文件及相关WAL状态，保留可恢复副本；然后在项目根目录执行：

```powershell
. .\.tools\env.ps1
Set-Location .\chemai-backend
python -m alembic upgrade head
Set-Location ..\chemai-frontend
npm ci
npm run build
```

新增迁移0007创建预警、检查及审计表，并按用户确认修复旧practice_items两个唯一约束重名。在线复制换表保留全部题目、答案、索引及外键关系，两个唯一约束的列和含义不变；不修改旧学习记录的值。按现有启动脚本配置JWT与数据库后启动，首次当日日检可基于已有正式证据创建预警。未配置AI不影响学情分析。

回滚时先停止应用和warning worker；可回滚应用但保留新增表以保留审计。如确需 `python -m alembic downgrade 0006`，先单独导出并备份新增预警、检查及处理事件：降级会删除这些新表。不得降级或覆盖原有考试、练习和复习数据。

## 隔离演示和验证

在项目根目录运行，数据库路径必须是 `.tools/verification` 下尚不存在的新文件：

```powershell
. .\.tools\env.ps1
python chemai-backend/scripts/dashboard_demo.py --database .tools/verification/dashboard-local-demo.db --port 8012
```

打开 `http://127.0.0.1:8012/dashboard`，合成教师为 `dashboard-teacher`，演示密码 `Dashboard-QA-2026!`。仅用于隔离演示，非部署账号。包含50名学生、10场考试、10000条正式答案及1条待复核答案、空班和新旧诊断；不读取正常业务库，不调用AI。脚本拒绝打开已有数据库，旁边生成ids和性能metrics JSON。

另一个PowerShell进程可执行浏览器验收：

```powershell
. .\.tools\env.ps1
$env:DASHBOARD_QA_URL='http://127.0.0.1:8012'
node chemai-frontend/tests/dashboard-e2e.cjs
```

浏览器报告与截图位于 `.tools/verification/dashboard-browser`。测试只能指向上述合成数据服务，会处理并重新检查演示预警。自动测试创建临时数据库；不测试调度的既有API测试显式关闭warning worker，调度本身有独立启动、关闭、租约恢复和并发测试。

首版不包含跨班对比、PDF、家长推送、AI学习计划或完整考试/OCR工作台。
