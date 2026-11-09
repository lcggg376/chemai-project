# 学情面板与预警验收

验收日期：2026-11-09，Asia/Shanghai。范围为本变更及用户追加确认：`/dashboard`、`/api/dashboard/`、Chart.js、最近5场考试、连续两场严格低于60%第四类预警，以及旧练习表唯一约束名称兼容修复。

## Automated Verification

| 检查 | 命令/证据 | 结果 |
|---|---|---|
| 后端完整回归 | `python -m pytest -q --disable-warnings --tb=short --maxfail=2` | 518通过、1跳过，286.60秒；跳过项为需显式启用的真实模型验证 |
| 兼容迁移专项 | `python -m pytest tests/test_dashboard.py::test_constraints_and_migration_upgrade_downgrade -q --disable-warnings --tb=short` | 1通过；含实际练习题与答案的0006库升级/降级保持数据、外键、两个唯一约束分别拒绝重复 |
| 前端全部回归 | `node --test --test-isolation=none tests/*.test.js` | 42通过 |
| 生产构建 | `npm run build -- --logLevel error` | 通过；Chart.js独立延迟加载资源 |
| OpenSpec | `openspec validate add-learning-analytics-and-early-warning --strict` | 通过 |
| 空白检查 | `git diff --check`及新增文件扫描 | 通过；新增26个文件扫描无行尾空白 |

后端覆盖：正式性、来源分离、部分得分、重考、改分、未知/缺失证据、教师/学校隔离、诊断指纹、人工覆盖、四类阈值、单题复习、pending并发唯一、处理冲突及幂等、解除依据、同run恢复不重报、新run无冷却期重报、调度启动/关闭、租约及失败恢复、每日范围去重和迁移无漂移。前端覆盖：迟到响应、首次加载切班、局部失败、学生深链接守卫、URL恢复、图表取消与销毁、角标生命周期、处理失败保留备注。

## Browser Acceptance

执行 `DASHBOARD_QA_URL=http://127.0.0.1:8012` 对应的 `node chemai-frontend/tests/dashboard-e2e.cjs`，仅使用 `scripts/dashboard_demo.py` 创建的全新隔离库。控制台错误0，以下流程通过：

- 教师从 `/dashboard` 登录，真实班级概况、知识点得分率、热力图和5场趋势与API核对。
- 连续两场低分的5名合成学生高亮；全部学生名册可分页下钻；详情URL刷新恢复，Tab焦点保持在抽屉内，关闭返回面板。
- 空班/有数据班切换、桌面1440px、平板900px和窄屏430px无页面横向溢出；热力图/大表格在容器内横向滚动。
- 手动检查实际生成四类预警，查看量化依据、填写备注、处理归档、历史审计、独立检查立即重报；处理预警不抹去仍成立的低分高亮。
- 前进/后退恢复面板/预警路由；模拟趋势API 503只影响该模块，重试后恢复。

证据位于项目 `.tools/verification/dashboard-browser/`：`dashboard-desktop.png`、`dashboard-mobile.png`、`dashboard-tablet.png`、`student-insights.png`、`warning-history.png`、`result.json`。这些合成验收产物按项目规则忽略，不含正常业务学生数据。

## Performance

本机Windows、Python3.12.3、本地SQLite及无头Chromium，50名学生、10场考试、10000条正式答案＋1条待复核答案；API测量不含登录，浏览器采用新上下文预置合成令牌，包含页面脚本加载、身份读取及实际图表展示。

| 项目 | 测量 |
|---|---|
| 汇总API首次请求 | 0.7912秒，17条SQL |
| 汇总API两次热请求 | 0.8603／0.7675秒，均17条SQL |
| 浏览器首屏内容 | 2.4697秒 |
| 浏览器完整首屏及三图 | 2.4893秒，满足3秒目标 |

原先首屏重复请求汇总、热力图及趋势导致完整展示3.9649秒；改为同一响应携带首屏热力图和趋势，并在单请求内复用考试索引，独立接口保留用于分页/局部重试。无跨请求成绩或权限缓存。原始API测量见 `.tools/verification/dashboard-qa-20261109.metrics.json`，浏览器测量见上述result.json；本地测量不代表所有部署环境的时延保证。

## Migration and Scope

迁移0007增加预警表，并按用户明确确认修复 `practice_items` 的两个同名唯一约束；保留列、约束含义、全部记录、索引和外键，旧迁移0001–0006不变。旧迁移测试将写死的0006改为读取当前迁移头；权限/诊断等非调度测试显式关闭新日检线程，调度单独验证，避免隔离测试直接改库与后台日检写入竞争。

正常业务库未被升级或用于验收。部署需停服、备份并显式迁移至0007；回滚前停止worker，降级前导出新增预警审计。详见 `chemai-backend/docs/dashboard.md`。跨班对比、PDF、家长通知、AI学习计划和完整考试/OCR不在本轮。
