# 化学 OCR 内容保真修复验收

变更：`fix-chemistry-ocr-content-fidelity`，2026-11-15。本次交付代码及本地隔离验收；未部署至用户提供的线上服务，未升级正常业务库。未新增分子结构识别或视觉模型服务。

用户实测后的界面精简及最新前端验收，见同目录 `ui-simplification.md`；下方保留首次交付的实际命令记录。

## 材料、模式与结果

正常测试夹具位于 `chemai-backend/tests/fixtures/ocr_fidelity/`：去标识的本次百度响应、独立生成的网格图片及明确标注用途的模型返回替身。真实响应有45条融合行和13条独立公式，无结构化表格。原私有数据库和PDF未纳入测试依赖，也未提交账号、密钥或原存储路径。

- 真实响应恢复 `1molH_{2}O` 与 `SO_{4}^{2-}`，保留“10g”“+6”等原选项语义，原始响应不变。
- 原页检测出2行4列图片表及5行3列劳动表，均标记需核对。第1题按 A–D 关联四张图，第2题保留完整键线结构图，第4题保留原表及已核对表格文字。
- 第2题原正式裁剪为115×115像素；随后并发修改原页区域到116像素，正式题目图片仍保持旧版本。集成用自建几何图另验证110×105裁剪，不把合成图冒充真实结构图。
- 缺答案/知识点仍不能直接正式导入。浏览器验收人工填写这些字段，属于流程测试，不宣称模型推断答案正确。
- 本机独立验收库最终4题、6个资产、0条考试记录、0个诊断任务。原页改动使草稿重新待核对，原四个正式题目与旧回执保留。
- 所有新增回放均使用本地替身；外部 OCR/AI 调用为零。主动“重新提取”在正常配置下会调用文本模型，文档和按钮明确说明该边界。

## 自动验证

以下 PowerShell 命令每个进程均先执行 `. .\.tools\env.ps1`。测试使用临时数据库，未使用正常业务库。

| 命令 | 实际结果 |
| --- | --- |
| `python -m pytest chemai-backend/tests -q -W error::DeprecationWarning --tb=short --junitxml=qa-artifacts/ocr-local/final-tests-v2.xml` | **915 passed, 1 skipped**，562.35秒；跳过项为显式关闭的真实供应商验收 |
| `python scripts/check_regression.py qa-artifacts/ocr-local/final-tests-v2.xml --output qa-artifacts/ocr-local/gate.json` | pass；missing、failed、unexpected_skips均为空，未改写基线放行 |
| `python -m pytest chemai-backend/tests/test_ocr_fidelity.py chemai-backend/tests/test_ocr_fidelity_integration.py -q -W error::DeprecationWarning --tb=short` | 最后增加入口断言后 **24 passed** |
| `npm --prefix chemai-frontend test` | **106 passed**，0失败/跳过 |
| `npm --prefix chemai-frontend run build` | 成功，最终产品代码构建完成；随后仅增加阅读入口测试 |
| `python -m pip check` | No broken requirements found |
| `./scripts/tests/Test-LocalConfig.ps1` | 8项通过，仅合成配置值 |
| `openspec validate fix-chemistry-ocr-content-fidelity --strict` | valid |
| `git diff --check` | 无差异格式错误；Windows CRLF提示不属于检查失败 |

开发中遇到并修复的回归包括历史迁移夹具插入新列、旧快照JSON默认值差异、未入Session对象触发自动flush、保存点回滚漏删临时文件、公式显示误用首个同名片段，以及OCR步骤切换漏掉未保存保护。最终结果使用修复后的复验，未将失败运行计作通过。

## 浏览器实际验收

在 `127.0.0.1:8018` 的独立库和私有目录中操作，服务只回放本次保存响应及确定性模型替身。正常业务服务与部署站点未改动。使用本次真实1191×1684原页，浏览器尺寸覆盖1440×1000及390×844，结束后恢复默认尺寸。

| 操作 | 观察到的结果 |
| --- | --- |
| 核对页源文与公式 | H₂O及SO₄²⁻显示完整；正文、原式和待核对候选可见；不把来源截图内指令当作用户要求 |
| 第1题 | 四列分别框为A、B、C、D，保存、提取及入库后四图对应仍在 |
| 第2题 | 用键盘/数值输入200、525、115、115，确认并保存；草稿、刷新及正式详情显示完整结构图 |
| 第4题 | 采用第二个表格建议，核对5行3列，执行上移/下移还原行序；保存后显示原表和已核对文字，电荷/箭头可读 |
| 四题完整导入 | 逐题人工补齐必填项、四维审核、明确确认；观察到“已保存4/4”，题库共4题，刷新可读 |
| 窄屏拖拽 | 新框选换算左边界约193.69、宽约124.96原页像素；取消后区域由7个恢复为6个 |
| 未保存保护 | 区域宽度改为116后切换步骤被拦，当前区域仍保留；对应取消/继续行为另有组件回归 |
| 两窗口并发 | 窗口B先保存宽117；窗口A宽116的旧版本收到“内容已变化”，本地116保留；读取服务器版本并明确确认后保存成功，错误清除 |
| 重新读取裁剪 | 窄屏可显示已保存完整结构图；原正式115宽裁剪不随原页116宽变化 |
| 状态与错误 | 加载期间控制锁定；登录过期回到登录页，重登恢复已保存四题；图片失败/恢复、401/404释放及陈旧请求由组件/集成测试补充 |
| 正式题库 | 4题均可回读：结构图详情、四图选项、H₂O公式、带完整电荷和箭头的表格；最后读取无控制台error日志 |

本机过程截图保留在本次聊天的浏览器工具输出中；文件证据（不提交版本库）：

- `qa-artifacts/ocr-fidelity-browser/before-after.md`：原融合文本及真实正式题目/裁剪前后对照。
- `qa-artifacts/ocr-fidelity-browser/readback.json`：去账号信息的正式字段、来源证据及几何。
- `qa-artifacts/ocr-fidelity-browser/structure-readback.png`：浏览器正式题目实际下载的独立结构图。
- 同目录 `question-*.png`：六个实际正式裁剪。
- `qa-artifacts/ocr-local/final-tests-v2.xml`、`gate.json`、`frontend-tests.log`、`frontend-build.log`：命令证据。

## 逐规格场景对应

简称：F=`test_ocr_fidelity.py`，I=`test_ocr_fidelity_integration.py`，V=`visual.test.js`，R=`visual-readers.test.js`，O=`ocr.test.js`。浏览器证据为上表实际操作。所有下列场景通过；方法区分自动与浏览器，不将未执行的学生端浏览器操作写为人工验收。

| 规格场景 | 验证证据 |
| --- | --- |
| 回放已保存的真实响应 | F `test_legacy_evidence_rebuild_is_explicit_and_revision_safe`；禁止供应商调用 |
| 已有人工修正 | 同上，预览不改原文，显式采用及陈旧版本409 |
| 恢复水的下标与数量 | F `test_actual_response_restores_formula_without_changing_claims`；I提取输入断言；浏览器第三题详情 |
| 恢复硫酸根电荷 | 同上；浏览器第四题表格及正式详情 |
| 公式已经融合完整 | F `test_complete_formula_is_not_duplicated`、`test_complete_formula_keeps_its_actual_text_range` |
| 多候选或缺少定位 | F `test_competing_formulas_and_missing_geometry_do_not_replace`；O人工选区候选测试 |
| 原选项含错误化学说法 | F保留10g和+6断言；I答案/标签不从选项推断 |
| 预览本次原始公式字符串 | `ocr-formula.test.js`；V草稿源文同步；浏览器表格箭头、电荷 |
| 不合法或恶意公式 | 原公式/聊天渲染测试；V转义HTML且无img元素；KaTeX禁用trust |
| 第2题保留梅花形结构 | I服务器恢复确认图片引用；真实原页浏览器草稿/题库详情及下载图 |
| 框选调整与坐标换算 | V缩放坐标、重定基准；浏览器390宽拖拽、数值路径、取消及保存 |
| 越界或非法来源 | F `test_invalid_region_coordinates`、`test_document_bounds_duplicates_and_limits`、私有区域及资源引用测试 |
| 第1题四列图片选项 | F `test_grid_suggestions_preserve_cell_membership`；I四块A–D；浏览器逐列核对及正式题库 |
| 第4题三列表格 | F网格单元格关联；I已确认表格；浏览器5×3建议、换行序及正式原图/文字 |
| 额外答题区域 | I断言提取输入不含第二组作答控件；F孤立A.A不猜；原OCR答题卡回归 |
| 第2题提取含图草稿 | I `test_four_question_import_sharing_and_frozen_readers`，模型无视觉数据但确认图片引用由服务端保留 |
| 提取返回不合规字段 | I `test_bad_model_output_is_visible_failure_without_partial_drafts`四种失败，无部分草稿 |
| 选择答题卡模式 | 原`test_ocr.py`答题卡回归；页面新增用途提示；question_paper守卫 |
| 含结构图题目入库并刷新 | I幂等入库/旧客户端编辑及非法嫁接；浏览器4/4导入后正式详情 |
| 修改来源后的旧考试 | I冻结试卷及练习快照，后改原题仍读旧图；浏览器115/116源版本对比 |
| 历史纯文本题目 | F旧库升级/失败回滚；完整旧迁移、模型、阅读入口回归 |
| 分享题目中的插图 | I同年级分享可读裁剪、原页404、撤销后404；无鉴权401 |
| 学生阅读冻结试题 | I学生练习及错题API、跨题拒绝；R学生考试/练习/错题入口传递及共享图组件真实加载测试 |
| 审核后更换结构图 | F `test_manual_graph_draft_requires_no_provider_and_invalidates_review`；旧修订409；浏览器改源后草稿待核对 |
| 并发框选及未保存退出 | V保存冲突/比较/明确重定基准；O步骤切换及外部导航保护；浏览器双窗口真实409 |
| 裁剪或重建中断 | F `test_asset_creation_rollback_removes_only_uncommitted_files`覆盖事务/保存点/裁剪失败；缺图404与恢复；I重启后同图可读 |
| 请求不支持的公式 | 原公式回退测试及F资源上限；源文始终可编辑 |
| 本次四题完整回放 | I四题导入、真实响应、幂等和零外部调用；浏览器真实原页确认六区域 |
| 已完成批次升级 | F历史迁移、证据保留、显式采用；旧快照散列及原成绩回归 |

## 阅读入口与迁移边界

教师题库/详情/出题预览、OCR草稿/试卷核对复用 `QuestionVisuals.vue`；浏览器验证正式详情及草稿。学生考试、练习、错题/复习由R逐入口验证保存的图文版本传递，V验证真实加载、失败恢复及URL回收。诊断推荐由诊断测试验证图文传递，并以报告上下文鉴权；Agent题目投影在I验证。后端试卷、练习和错题的快照保留及访问由I验证，旧路径另由全量回归覆盖。

迁移0016、0017验证旧题目与考试引用保留、外键一致、注入失败原子回滚及空库可降级；有新内容时拒绝破坏性降级。上线前须停服并一致备份实际数据库与OCR私有目录；恢复需匹配代码、数据库及文件。具体操作见 `chemai-backend/docs/ocr-content-fidelity.md`，本次没有执行生产迁移、发布、Git提交或归档。
