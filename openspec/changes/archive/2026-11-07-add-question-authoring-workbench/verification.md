# 出题工作台核对与验收记录

日期：2026-11-07。依据：最初四项功能要求、24 号出题设计相关章节、25 号四维审核设计，以及本变更两个 delta specs。本记录区分自动化、浏览器验证和用户人工验收，不以代码存在或历史测试通过代替完成证据。最终结果见末节：29/29 项任务、41 个场景完成验收；中间阶段的未完成状态保留作历史记录。

## 本轮执行结果

| 检查 | 命令/环境 | 结果 |
|---|---|---|
| 修改前基线 | 后端目录 `python -m pytest -q` | 298 passed，81.71 秒；测试使用临时库及真实 Alembic 迁移 |
| 审核缺口复现 | `python -m pytest tests/test_audit_regression.py -q`，修复前 | 5 failed / 7 passed，明确复现无关上标降级、末尾 `+` 被截断、全文条件串用 |
| 其他缺口复现 | `python -m pytest tests/test_workbench_acceptance.py -q`，修复前 | 2 failed / 19 passed，普通登录令牌可冒充 AI 草稿凭据、审核内部异常无受控响应 |
| 迁移修复前一次回归 | 后端目录 `python -m pytest -q` | 334 passed，34.83 秒；后续新增专项后完整回归出现既有迁移比较失败，不能作为最终结果 |
| 公式回归 | 根目录 `node --test --test-isolation=none chemai-frontend/tests/formula.test.js` | **3 passed**；mhchem、文本/链接安全、无效公式恢复 |
| 最终前端构建 | 根目录 `npm --prefix chemai-frontend run build` | **通过**；Vite 7.3.7，最终入口 JS 390.21 kB，gzip 122.23 kB |
| 最终后端回归（0002 后） | 后端目录 `python -m pytest -q` | **340 passed**，66.79 秒；2026-11-07 最终重跑，迁移一致性检查通过，一条既有 Starlette/AnyIO 弃用提示 |
| 工作区差异 | `git diff --check` | 通过；另单独检查新增文件末尾及规划结构 |
| OpenSpec | `openspec validate add-question-authoring-workbench --strict` | 通过，实施任务不因规划完整而自动完成 |

命令前加载 `.tools/env.ps1`。本轮不修改 Alembic `0001`，不创建或覆盖正常业务库数据；浏览器使用 `.tools/verification/workbench_acceptance.py` 启动的独立 8011 验收服务，数据库文件名为随机 `workbench-acceptance-*.db`，通过现有迁移初始化。测试供应商响应是模拟数据，不是真实 DeepSeek 调用。

## 代码核对与修复

| 原始要求/设计 | 已有内容 | 本轮补齐 | 未完成/边界 |
|---|---|---|---|
| 手动创建 | Vue3 表单、四选项单选和三类文本答案、题库创建、校验和保存 | 单选及非选择题持久化与字段/权限验证，实际浏览器录入入库 | 六选项和推断题未纳入本次 MVP，未冒称完成全文设计 |
| AI 辅助 | 知识点请求、兼容服务接口、可编辑草稿、教师确认、不自动入库 | 严格草稿用途/有效期/本人归属，普通登录令牌不可冒用；响应异常及改写后来源回归；B10 真实 DeepSeek 浏览器闭环 | 真实服务已通过；教师仍须核对生成内容 |
| 题目列表 | 搜索/筛选/分页/编辑/删除 | 中文仅标签、字面通配符、23 条分页、事务/时间/来源验证；浏览器组合筛选和删除保护 | 无 OCR、RAG、组卷/发布扩展 |
| 出题历史 | 复用本人题目查询、创建时间及标识倒序 | 两种来源、同时间分页、编辑保留创建时间、删除同步及浏览器历史回读验证 | 历史指当前保留题目，不包含已删内容和草稿恢复 |
| 配平审核 | 元素计数、括号、上下标 | 按独立方程式解析；错误不被无关上标降级；禁止片段计数证明整式通过 | 离子电荷、无法可靠解析条件式和复杂结构保持 warning |
| 条件/产物/结构 | 部分规则、四维报告 | 条件关联当前反应；产物端精确物种提示；结构文案限定基础格式；异常返回 503 并阻止写入 | 条件/产物仍保留人工复核，不声称完整语义审核 |
| 浏览器交互 | 登录、预览、复核、保存及未保存提醒 | 取消覆盖改用页面确认框；重置取消被尊重；审核中内容变动不能获得旧报告；401 清理个人编辑状态 | B08 页面内取消及 B11 用户人工确认原生关闭/刷新取消恢复均通过 |
| 化学渲染 | 普通 LaTeX 可渲染 | 浏览器发现 mhchem 入口不一致，统一为 ESM `katex/contrib/mhchem`；预览 H₂O 正常，HTML 仅呈现文本 | 无效命令显示错误内容且能返回编辑，不执行文本内脚本 |

## 浏览器证据索引

- **B01 登录与角色**：错误密码显示失败；教师登录进入工作台；在一次性库停用验收教师后，下一列表请求回到登录；学生登录显示仅教师可用。随后恢复验收账号，仅用于继续测试。
- **B02 缺少 AI 配置**：输入“氧化还原反应”，点击生成，显示缺少配置提示，无草稿入库；随后正常切换手动出题。
- **B03 单选闭环**：输入化学反应题干、A/B/C/D、答案 A、解析及知识点；预览→审核→复核→入库为 #27；修改解析、选项、答案、难度、标签、题型后保存按钮失效，重新审核后可复核。回读保存内容仍正确。
- **B04 非选择题/公式安全**：创建“验收专用题库”，录入填空及答案“水”，解析留空，入库为 #28；回读后 `\ce{H2O}` 产生一个 MathML 下标节点，`<img ... onerror=...>` 作为普通文本显示，页面无注入图片节点；无效公式仍可返回编辑。
- **B05 多页历史**：27 道题目显示两页；第二页有 7 项；历史中手动与 AI 标记均可见，AI 标记是验收种子数据，不代表真实服务生成。
- **B06 组合检索与空结果**：不存在关键词显示“没有匹配的题目”；关键词“化学式”+基础+AI 辅助显示 12 道题。
- **B07 删除**：取消删除后题目保留；删除已被考试引用的 #1 显示冲突并保留；未引用的验收 #28 删除成功且当前筛选变为空结果。
- **B08 页面内未保存保护**：取消清空、切换模式、生成新题、编辑另一题、新建和退出账号，原草稿保留；确认放弃后再执行操作。确认框只存在一个。浏览器原生 `confirm` 曾使自动化连接阻塞，已改为页面内确认框；原生 beforeunload 的关闭/刷新取消分支未完成实测，不据此勾选完整任务 5.4。
- **B09 响应式**：1440px 桌面检查；430px 设置下，文档 clientWidth 和 scrollWidth 均为 415，主要字段/操作可访问，无横向溢出；完成后恢复默认视口。
- 截图（本机验收附件）：`../../../../.tools/verification/workbench-acceptance.jpg`、`../../../../.tools/verification/workbench-unsaved-dialog.jpg`。附件为一次性验收账号，不含业务数据或密钥；后者保存了草稿保护提醒。

## Scenario 对应表

自动化测试名以仓库 `chemai-backend/tests/` 为基准；W 为 `test_workbench.py`，A 为 `test_workbench_acceptance.py`，R 为 `test_audit_regression.py`，F 为前端 `tests/formula.test.js`。浏览器编号对应上节。

| 工作台 spec Scenario | 自动化或浏览器依据 | 判定 |
|---|---|---|
| 教师登录进入页面 | B01；既有 `test_three_role_login` | 通过 |
| 缺失或失效的登录凭证 | A `test_anonymous_and_expired_all_routes` / `test_revoked_login_workbench`；B01 | 通过 |
| 非教师访问 | A `test_all_routes_role`；B01 | 通过 |
| 有效手动题目入库 | W `test_crud_and_isolation`；A `test_nonchoice_contract`；B03/B04 | 通过 |
| 无效字段或选项 | W `test_validation` | 通过 |
| 创建目标题库 | W `save_data` 经真实 API 建库并保存；B04 | 通过 |
| 根据氧化还原知识点生成草稿 | W `test_ai_draft_and_provenance` / A `ai` 受控响应 | 模拟及真实 DeepSeek 闭环通过（B10） |
| 教师修改后确认入库 | A `test_ai_modified_content_keeps_origin` | 接口及真实 DeepSeek 浏览器闭环通过（B10） |
| AI 返回不合规或不匹配内容 | A `test_bad_ai_response`；W `test_ai_invalid_and_blocked` | 通过 |
| 服务未配置或调用失败 | A `test_ai_transport_failure`；W `test_ai_config_failure`；B02 | 通过 |
| 中文知识点搜索 | W `test_crud_and_isolation`；A `test_search_pagination_history` | 通过 |
| 多页和空结果 | A `test_search_pagination_history`；B05/B06 | 通过 |
| 搜索词包含通配符字符 | A `test_search_pagination_history` | 通过 |
| 修改题干和答案 | W `test_crud_and_isolation`；A `test_ai_modified_content_keeps_origin` | 通过 |
| 确认删除未被引用的题目 | W `test_crud_and_isolation`；B07 | 通过 |
| 删除被引用题目 | W `test_cross_owner_bank_and_referenced_delete`；B07 | 通过 |
| 手动和 AI 出题均可回顾 | A `test_search_pagination_history`；B05 | 受控数据及真实 AI 来源闭环通过（B10） |
| 同校他人或跨校对象 | W `test_crud_and_isolation` / `test_cross_owner_bank_and_referenced_delete` | 通过 |
| 伪造来源或审核状态 | W `test_validation` / `test_ai_draft_and_provenance`；A `test_draft_credential_rejection` | 通过 |
| 预览含化学式的题目 | F 化学下标回归；B03/B04 | 通过 |
| 不可信文本和窄屏 | F HTML/链接及无效命令回归；B04/B09 | 通过 |
| 放弃未保存的修改 | B08 页面内覆盖/退出取消；B11 用户人工确认刷新、关闭提醒及取消保留文字 | 通过（自动化与人工证据结合） |

| 审核 spec Scenario | 自动化或浏览器依据 | 判定 |
|---|---|---|
| 展示审核报告 | R `test_report_contract_and_coverage`；B03 | 通过 |
| 部分维度覆盖不足 | R `test_report_contract_and_coverage` / `test_no_partial_pass` | 通过 |
| 普通方程式未配平 | W `test_review_and_server_reaudit` / `test_conservative_coverage` | 通过 |
| 括号及不同下标格式 | W `test_balance_formats` | 通过 |
| 无关上标不能掩盖已验证错误 | R `test_independent_error_stays_blocked`；A `test_mixed_error_all_paths` | 通过 |
| 仅含无法支持的离子方程式 | W `test_conservative_coverage`；R `test_no_partial_pass` | 通过 |
| 支持和不支持的方程式混合 | R `test_no_partial_pass` | 通过 |
| 审核服务内部异常 | A `test_audit_exception_fails_closed` | 通过 |
| 燃烧或分解条件缺失 | R `test_condition_scoped_to_reaction`；B03 燃烧提示 | 通过；R `test_decomposition_condition` 补充催化/加热专项 |
| 常见不稳定产物 | R `test_unstable_only_product` | 通过 |
| 结构覆盖有限 | R `test_no_partial_pass`；B03 报告限定文案 | 通过 |
| 硬拦截不可由教师勾选绕过 | W `test_review_and_server_reaudit`；A `test_mixed_error_all_paths` | 通过 |
| 警告题目经人工确认保存 | W `test_review_and_server_reaudit` / `test_crud_and_isolation`；B03 | 通过 |
| 修改后旧结果失效 | W 服务端重新审核；B03 浏览器按钮及复核失效 | 通过 |
| AI 生成配平硬错误 | W `test_ai_invalid_and_blocked`；A `test_mixed_error_all_paths` | 通过（受控 AI 响应） |
| 干扰选项包含错误反应 | A `test_distractor_does_not_block`；B03/B04 可见范围说明 | 通过 |

## 初次验收未完成项与归档门槛（历史记录，已由后续验收关闭）

1. **任务 5.4**：页面内取消保护及无 AI 配置降级已验证；浏览器原生关闭/刷新 beforeunload 的取消和恢复仍需实测，不能将代码存在记为完整验收。
2. **任务 6.2**：真实 DeepSeek 浏览器闭环未执行。用户明确表示密钥可稍后配置；当前进程三个 LLM 配置均未设置。本轮不要求用户立即提供密钥，不用模拟响应代替。
3. **任务 6.1**：最终自动化和构建已通过，但部分场景仍缺完整证据，因此综合验收保持未完成。待上述证据补齐后核对最终版本再勾选。

变更维持活动状态，不执行 archive，不同步成“已验收完成”的主规格。后续继续时使用同一变更，无需重新 propose。


## 用户批准的基础迁移修复

原始全量验收最后一次出现 336 passed / 1 failed（40.51 秒），失败为 `test_migration_roundtrip_and_no_schema_drift`：三张表的成对唯一约束名称相同，Alembic 将不同列集合比较为同一项。用户随后明确批准纳入修复，新增任务 7.1–7.3，不修改原 0001。

修复仅给 students、exam_papers、exam_paper_questions 的六项唯一约束命名并新增 0002。SQLite 迁移专用连接在事务外关闭外键，表替换及数据复制位于同一显式事务，提交前检查全库外键，随后恢复连接设置；应用连接仍默认开启外键。正反向均保留所有唯一约束，不使用会按同名键覆盖约束的 batch 映射。

专项命令：`python -m pytest tests/test_migration_0002.py tests/test_models.py::test_existing_schema_conflict_is_atomic tests/test_models.py::test_migration_roundtrip_and_no_schema_drift -q`，结果 **5 passed**，2.04 秒。覆盖 18 张表的完整教学引用链原值/索引快照、升级/降级/再升级、命名唯一、模式无差异、两组试题唯一性与外键拒绝非法写入，以及复制后注入失败和外键异常的事务/版本号回滚。正常业务库未执行升级；部署前须停服并取得一致备份。

| 新增工作台 spec Scenario | 依据 | 判定 |
|---|---|---|
| 已有数据升级和回退 | `test_migration_0002.py::test_existing_data_upgrade_downgrade`、既有迁移往返测试 | 通过 |
| 迁移中断 | `test_mid_rebuild_failure_is_atomic`、`test_foreign_key_check_failure_rolls_back` | 通过 |

上述修复关闭基础迁移缺口，不替代原生浏览器关闭/刷新提醒或真实 AI 联调验收。

该阶段状态（历史）：用户批准扩展后 27 项任务中 24 项已验证完成。当时任务 5.4、6.1、6.2 保持未完成；新增基础迁移问题已修复。后续真实 AI 和人工浏览器验收见 B10、B11，最终状态见末节。


## 本地配置文件追加验收

用户要求已落实：本机 `chemai-backend/.env` 预填服务地址和模型，密钥留空；`start-workbench.ps1` 在构建及迁移前加载本地配置。`git check-ignore chemai-backend/.env` 确认该文件不进入版本管理。配置示例不含密钥。

`& ./scripts/tests/Test-LocalConfig.ps1`：8 项检查通过，覆盖缺失文件、UTF-8 BOM/引号、环境变量优先、空值、表达式保持字面值，以及未知项/引号错误/重复项拒绝且不部分应用、不回显值。启动脚本 PowerShell 语法检查通过。测试仅使用独立临时文件和合成值，未读取用户真实密钥或启动/迁移正常业务库。

| 新增工作台 spec Scenario | 依据 | 判定 |
|---|---|---|
| 用户填写文件后启动 | 启动脚本导入调用、`Test-LocalConfig.ps1` 8 项检查、语法检查及 Git 忽略检查 | 配置加载通过；真实服务调用仍待任务 6.2 |

本次追加 8.1–8.2 两项任务已验证完成；当前为 26/29 项完成，原 5.4、6.1、6.2 三项仍未完成，不归档。

## 真实 DeepSeek 联调通过（B10）

2026-11-07 用户确认本地 `.env` 已填好。通过既有加载器读取密钥，未将其写入聊天、日志、命令参数或验收附件。只访问配置的 DeepSeek 官方 HTTPS 服务，模型列表鉴权 200，`deepseek-flash` 可用。受限网络首次 ConnectError，允许联网后短请求通过；另遇到一次上游 503。诊断仅记录状态、长度和耗时，未改动应用请求参数或用模拟响应替代。

**B10 真实闭环**：在独立 8011 验收服务与随机临时数据库中登录教师，输入“氧化还原反应”生成中等单选草稿。实际模型 HTTP 200，finish_reason=stop，生成请求约 10.7 秒，返回非空合规 JSON。题目涉及 NaBH4 与水反应；核对 NaBH4 + 2H2O = NaBO2 + 4H2 原子守恒及氢元素的电子得失，正确答案 B。四维报告保留 warning 和明确人工复核范围。

生成前及生成后未确认时均为 26 题。随后在浏览器修改题干、追加教师解析，观察旧审核失效、保存不可用；重新审核、复核确认后保存为 #27。我的题库及出题历史搜索“真实联调验收”均返回该题，来源“AI 辅助”。底层独立验收库校验题目总数 27、source=ai、answer=B、四个选项、教师修改已持久化、warning 未被人工确认改写为 passed。密钥从未传给浏览器。

证据：`.tools/verification/deepseek_live_result.json`（仅非敏感断言和供应商元数据）、`.tools/verification/deepseek-live-history.jpg`（浏览器历史截图）。测试结束后停止独立服务，不改动正常业务库。

本轮重试了原生刷新保护：在已保存题目上输入未保存标记后调用刷新，页面及输入未变化，但浏览器工具没有提供可供操作的原生弹窗句柄，无法证明“用户明确取消后恢复”分支。未把这个结果当作完整通过；改用页面内放弃确认退出该未保存测试，底层已保存内容没有被改变。

**B10 完成时状态（历史）：27/29 项完成，6.2 已勾选，当时 5.4、6.1 尚待 B11 人工证据。** 本节更新之前“真实 AI 未配置/未执行”的历史记录，最终结果见末节。

## 最终人工验收与回归（最终状态）

**B11 用户人工验收**：2026-11-07，用户在对话中明确反馈：“刷新和关闭都有提醒，取消后文字保留”。据此确认未保存编辑时，刷新和关闭均触发原生提醒，取消后原文字保留。本项依据用户实际操作反馈，未声称自动化工具操作了原生弹窗，也未推断浏览器品牌或版本。结合 B08 的页面内草稿覆盖取消、B02 的无 AI 配置手动流程及错误恢复，任务 5.4 完成。

对最终应用代码重新执行：后端 `python -m pytest -q` 为 **340 passed，66.79 秒**；公式 `node --test --test-isolation=none chemai-frontend/tests/formula.test.js` 为 **3 passed**；`scripts/tests/Test-LocalConfig.ps1` 为 **8 项检查通过**；前端 `npm --prefix chemai-frontend run build` 为 **通过，1.41 秒**。差异检查、变更及主规格严格校验作为归档检查执行。使用独立临时数据库，未升级正常业务库，未输出密钥。

两个 specs 的全部 **16 项需求、41 个 Scenario** 已与上述自动化、浏览器及用户人工证据逐项对齐；任务 **29/29 完成**，5.4 和综合验收 6.1 的最后门槛关闭。本节替代前述各阶段的未完成状态。保守四维规则的边界不变：复杂条件、离子电荷、结构及选项/答案仍须教师复核，不宣称交付两份设计文档的全部远期功能。

已同步 `chemistry-question-audit`、`question-authoring-workbench` 至 `openspec/specs/`，逐字核对 Purpose、全部需求及场景与 delta 一致，主规格无 delta 操作标题。变更严格校验、归档前后主规格严格校验（2 passed）、`git diff --check` 均通过。

已归档至 `openspec/changes/archive/2026-11-07-add-question-authoring-workbench/`，保留 `.openspec.yaml` 及全部证据。归档后再次核对两个主规格与归档 delta 完全对应，tasks 为 29 项完成、0 项待办；活动变更列表中已移除此变更，未改动另一项 `add-data-models-and-auth`。已停止本次独立人工验收服务。
