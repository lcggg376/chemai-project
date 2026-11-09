# 学生端六页验收记录

本变更按用户最新确认实施：首页、我的考试、练习、错题复习、报告、设置六个业务页；四栏首页／练习／错题／我的。AI助教、七日计划和本人诊断为二级功能，复习保留两个来源。参考本仓库20、21号设计及既有已确认业务规则。本记录随实现一并提交；变更未归档，正常业务库未升级。

## 已执行检查

| 检查 | 结果 | 本地证据 |
| --- | --- | --- |
| 后端全量回归 | 608 passed，1项既有skip | `qa-artifacts/student/backend-tests-final.txt` |
| 此后补齐的学生权限／契约／计划三来源／密码边界与首尾空格／考试分页与冻结／迁移专项 | 54 passed | `qa-artifacts/student/student-tests-final.txt` |
| 前端全部组件与回归测试 | 58 passed | `qa-artifacts/student/frontend-tests-final.txt` |
| Vue生产构建 | 通过 | `npm --prefix chemai-frontend run build -- --logLevel error` |
| 六页与家长／改密浏览器闭环 | 通过，无pageerror | `qa-artifacts/student/browser/results.json` |
| 四题型、正式复核、强化／复习、报告闭环 | 通过，无pageerror | `qa-artifacts/student/journeys/results.json` |
| 断流、重连、停止／重试、后退取消、失败保存及焦点恢复 | 通过，无pageerror | `qa-artifacts/student/recovery/results.json` |
| 最终演示标识、认证深链接、恶意next、误角色、考试行与计划日期返回 | 通过，无pageerror | `qa-artifacts/student/final-smoke-results.json`；`tests/student-navigation-e2e.cjs` |
| 0008→0009旧数据、降级／再升级、FK与DDL失败回滚 | 通过 | `tests/test_student_migration.py`；全量内含模型漂移检查 |
| 真实LLM流与计划输出结构 | 通过：31个片段，七日结构有效 | `qa-artifacts/student/real-provider-results.json` |
| OpenSpec strict与diff空白检查 | 通过 | `openspec validate add-student-six-page-experience --strict`、`git diff --check` |

全量与学生专项有重叠，不能把608与54相加作为用例总数。原有可选环境用例保持1项skip；唯一warning为Starlette TestClient的既有弃用提示。

浏览器只使用 `scripts/student_demo.py` 产生的 `qa-artifacts/student/` 合成库。最终复验服务为8023：从0001迁至0009的新库，五场不同考试、十一份考试尝试、合成教师／学生／家长及生成照片。演示替身仅由该显式启动器注入，并通过X-Student-Demo响应头标明fixture；产品服务没有假成功降级。

桌面／手机截图包括 `browser/home-desktop.png`、`exam-detail.png`、`plan-practice.png`、`chat-375.png`、`chat-430.png`、`chat-900.png`、`chat-1280.png`，`journeys/report-mobile.png`、`recovery/short-viewport-input.png`。已目视检查首页与375px助教；各六页在375／430／900／1280px检测无页面横向溢出。小屏输入通过缩小到375×430视口模拟键盘占位检查，未使用实体手机。

## 业务与安全验收要点

- 题目生成仍执行化学审核；warning题由教师在浏览器中核对交付，未绕过审核以完成测试。填空、计算、实验均经真实教师复核接口确认后进入正式结果，内部核验原因不回显学生。
- 待教师复核、部分得分、正式完全正确和会话达量分别计算；七日／三十日／全部与来源筛选包括待复核数。上海跨午夜去重、改分重算与正式依据指纹均有断言。
- 三道变式正式全对后移入历史；回原筛选仍保留题目定位卡，可进入已掌握历史。未达标与主动返回保留原筛选、分页及展开项。
- 考试详情使用冻结快照，后改题库不改变历史；未完成不返回标准答案和解析。第二页详情刷新后返回原页。趋势同场多尝试只取最新完整一次。
- 计划先预览再确认，重复请求／重复开始不创建多份；替换归档原计划，依据变化409；无题与未达量不伪造完成。教师作业、到期复习、强化三种引用分别测试了真实来源与服务端模式。
- SSE上游真实流与下游帧均有验证；逐字节UTF-8和CRLF、异常EOF、截断、幂等、并发领取、租约中断、改密后旧流和迟到写入被覆盖。浏览器截断后重连沿用原运行，不重复消息。
- 照片实际格式／尺寸／像素限制、本人授权、OCR核对与显式确认被覆盖；图片文字不进入教师考试发布链路。助教不查询未开放标准答案，也无教师写工具。
- 发码、换码、过期、旧数字码拒绝、限流、两个家长竞争与幂等回执、绑定撤销均有服务端断言；浏览器完成学生→已有家长→授权摘要→学生撤销闭环。绑定只代表账号授权。
- 改密边界12／128、确认不一致、原密码错误／重复、并发修改及两个窗口旧token失效均有验证；原教师和家长认证回归保持。

## 场景映射

以下引用为可重复执行的证据集合，而非仅看页面存在：

- **S**：`chemai-backend/tests/test_student.py`，本人API、隐私、正式证据、计划、邀请、并发、工作器及流协议。
- **M**：`tests/test_student_migration.py`、`tests/test_models.py`，旧数据、漂移与事务迁移。
- **A**：`tests/test_auth.py`、`tests/test_token_permissions.py`，既有三角色与对象隔离。
- **P**：`tests/test_practice.py`、`tests/test_spaced_review.py`、`tests/test_ocr.py`、诊断测试，原规则及正式证据链回归。
- **F**：`chemai-frontend/tests/student.test.js` 及既有前端组件回归，路由／SSE／安全渲染／迟到响应。
- **B**：`tests/student-e2e.cjs`，六页、考试详情、照片、计划、家长及改密。
- **J**：`tests/student-journeys-e2e.cjs`，教师布置／审核、四题型正式复核、错题／强化／复习、分区失败。
- **R**：`tests/student-recovery-e2e.cjs`，断流重连／显式重试、抽屉焦点、后退与保存失败、旧路径和小屏输入。

| 能力 | 规格场景 | 证据 |
| --- | --- | --- |
| parent-student-binding | 重发和刷新 | S邀请换码与HMAC、B一次性展示 |
| parent-student-binding | 过期和历史码 | S过期邀请／旧数字码 |
| parent-student-binding | 从学生发码到家长兑换 | B完整家长授权闭环 |
| parent-student-binding | 并发消费与重试 | S两家长竞争、同键回执与异内容409 |
| parent-student-binding | 撤销后旧令牌查询 | S绑定撤销、B旧家长令牌查询拒绝 |
| parent-student-binding | 查看他人绑定 | S本人角色与对象隔离、A可见子女守卫 |
| parent-student-binding | 多窗口穷举 | S数据库持久账号／IP限流 |
| parent-student-binding | 数据最小化 | S摘要白名单、A原权限回归 |
| student-account-settings | 设置与资料加载 | B设置页、R独立布局、S/me身份 |
| student-account-settings | 篡改身份字段 | S严格请求及额外身份字段拒绝 |
| student-account-settings | 错误和重复密码 | S原密码、重复与确认不一致 |
| student-account-settings | 正常改密 | S版本递增及12／128边界、B重新登录 |
| student-account-settings | 两个窗口登录后改密 | S两个token、B两窗口刷新 |
| student-account-settings | 历史账号不受影响 | A旧无ver令牌、S其他角色、M默认值 |
| student-exam-history | 旧考试补录 | S本人正式时间、P OCR实际时间回归 |
| student-exam-history | 题库修改 | S分页／冻结详情与源题改写 |
| student-exam-history | 越权和未完成 | S隐藏答案／他人404 |
| student-exam-history | 第二页进入并刷新 | S十二次尝试分页、B第二页详情刷新返回、最终导航浏览器原行定位 |
| student-learning-journeys | 教师任务继续与自主开始 | J教师布置及自主、P幂等开始 |
| student-learning-journeys | 计算题提交失败 | R保存失败保留输入、P四题型草稿与提交回归 |
| student-learning-journeys | 主观题仍在复核 | J三类主观题、S正式证据与待复核 |
| student-learning-journeys | 正式错误入本后刷新 | P考试／练习幂等贡献与改分、J错题读取 |
| student-learning-journeys | 强化完成前后返回 | J三题全对、定位卡及来源返回 |
| student-learning-journeys | 人工标记掌握 | P复习手动来源、F错题组件 |
| student-learning-journeys | 遮答案重答 | J到期复习、P隐藏标准答案 |
| student-learning-journeys | 第三次正式正确 | P三次正式正确与间隔转换表 |
| student-learning-journeys | 从薄弱知识点进入练习 | F路由知识点白名单、R本人诊断、J范围预填 |
| student-learning-journeys | 失效对象与篡改模式 | S计划三来源模式、P来源不可用及权限 |
| student-learning-plan | 有教师任务且存在旧计划 | S真实作业引用、M旧计划保持、B只读展示 |
| student-learning-plan | 无历史或无有效范围 | S无配置／范围及手选知识点、B目标表单 |
| student-learning-plan | AI失败与替换取消 | S失败保留／明确替换冲突、B确认交互 |
| student-learning-plan | 重复生成与陈旧激活 | S幂等、版本与正式依据冲突 |
| student-learning-plan | 双击任务与继续 | S重复任务同session、B真实会话跳转、最终导航浏览器原计划日期定位 |
| student-learning-plan | 复习已经完成 | S真实review来源、P到期与掌握状态守卫 |
| student-learning-plan | 待复核任务 | S正式进度动态重算、J主观题待复核 |
| student-learning-plan | 结果被修订 | S正式证据改分、P强化／复习重放及来源 |
| student-learning-plan | 目标题量未完成 | S无已确认题不能显示完成、P提前结束 |
| student-learning-profile | 正式与待复核并存 | S部分分、正式／待复核与来源／日期过滤 |
| student-learning-profile | 对象与教师信息隔离 | S本人守卫、A教师班级权限 |
| student-learning-profile | 同一天多次与历史补录 | S上海完成日、P OCR实际考试时间 |
| student-learning-profile | 同场多次尝试和修订 | S考试分页／去重趋势与改分 |
| student-learning-profile | 首次学习与无历史 | S无比较历史、F真实空态、B首页 |
| student-learning-profile | 不同来源的表现 | S来源独立统计、J报告正式样本断言 |
| student-learning-profile | 证据不足或旧三维 | 既有诊断测试与F诊断组件、R本人诊断 |
| student-learning-profile | 趋势失败而掌握成功 | J503曲线仍显示掌握，原位重试 |
| student-navigation | 从不同入口进入复习 | F from归属路由表、B两个复习入口 |
| student-navigation | 六页层级明确 | B六页刷新、F六页／四栏规范表 |
| student-navigation | 登录后恢复练习 | 最终导航浏览器认证前深链接与F路由恢复 |
| student-navigation | 恶意目标与错误角色 | 最终导航浏览器恶意next／误角色、F白名单、S角色401／403 |
| student-navigation | 旧强化和诊断链接 | F旧链接映射、R旧入口重定向 |
| student-navigation | 教师导航保持 | J原教师UI布置、审核与正式复核 |
| student-navigation | 取消后退后刷新 | R完整查询参数保留、J草稿刷新 |
| student-navigation | 旧请求迟到 | F既有组件迟到回归、S工作器迟到写隔离 |
| student-navigation | 小屏输入与对话 | B四种宽度、R375×430输入可达 |
| student-navigation | 独立数据区失败 | J曲线原位失败重试、B壳层角标独立 |
| student-tutor-chat | 历史恢复和删除 | S逻辑删除与持久历史、B刷新回放、R抽屉 |
| student-tutor-chat | 越权会话与并发发送 | S他人404与单对话活动运行409 |
| student-tutor-chat | 学生索要未完成作业答案 | S隐藏答案不进上下文、真实LLM启发式样本 |
| student-tutor-chat | 诱导跨角色工具 | S九工具严格白名单／学习记录计数不变 |
| student-tutor-chat | 分块事件与重连 | F逐字节UTF-8／CRLF、R原运行重连 |
| student-tutor-chat | 双击发送和冲突内容 | S同键一次消息与异内容409 |
| student-tutor-chat | 停止后供应商迟到 | S取消／账号版本隔离、B停止保留未完成 |
| student-tutor-chat | 无模型或重启中断 | S无配置真实失败／租约中断不自动重试 |
| student-tutor-chat | 手写化学式识别不准 | B照片修正H20→H2O并确认、S确认前409 |
| student-tutor-chat | 不支持文件与越权附件 | S伪装／PDF／5MiB及他人预览拒绝 |
| student-tutor-chat | 资料搜索未配置 | S真实配置判断、危险URL拒绝及失败状态 |
| student-tutor-chat | 跳转卡和恶意外部目标 | S服务端导航白名单、F站外与教师路径拒绝 |

## 外部能力与明确边界

当前.env存在LLM配置，已用纯合成化学提问真实验证启发式流，返回31段约4.17秒；另真实生成七日计划并经PlanContent验证。该结果只证明联通、协议和结构，不代表所有化学解释正确。

百度OCR及搜索当前未配置：未做真实手写识别准确率或真实搜索效果宣称。已验证私有图片上传、夹具识别、修正确认、缺配置失败、真实出处适配器结构与危险URL拒绝。需要部署方填入凭据后再验证实际供应商效果；不影响已完成的非AI学习功能。

开发过程中一次补充浏览器命令曾因自动审批额度无法完成而未执行；后续同一审批路径恢复后已经成功重跑，并非绕过审批。未修改工具目录ACL。正常业务库、原始材料及既有学习数据均未用于验收。
