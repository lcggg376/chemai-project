# 图文内容传递清单

此清单为任务1.3交付物。新增字段为 `visual_content`，所有正式图片均为独立、私有、不可变的裁剪资产。实际结果见同目录 `verification.md`。

| 环节 | 当前文件/合同 | 计划验证 |
| --- | --- | --- |
| 题目持久化 | `app/models.py` 的 Question；新增迁移0016/0017 | 空缺省图文JSON、隔离库迁移与旧数据读取 |
| 通用题目输入/赋值 | `app/question_contracts.py`；`services/question_authoring.py` | 可选图文合同、保留旧编辑中的图、拒绝嫁接资产 |
| 题目JSON校验 | `app/json_schemas.py` 的 QuestionSnapshot、SchemaJSON | 无图旧快照与有图新快照均可解析 |
| 教师题库/工作台投影 | `app/banks.py` 的 question_info；`app/workbench.py` 的题目投影 | 列表、详情、编辑回读均传递图文 |
| OCR投影/导入 | `app/ocr_api.py`；`services/ocr_import.py`；`services/ocr_grading.py` | 来源区域→草稿→审核指纹→独立插图→导入回执→考试快照 |
| 练习生成与回读 | `services/adaptive_practice.py` 的选题快照；`practice_api.py` | 已有题图文复制；新AI题缺省空；查看题目插图权限 |
| 复习/强化 | `services/spaced_review.py` 的 source_snapshot；`services/wrong_question_training.py` | 原考试/练习快照图文保持；旧快照不随原题更新 |
| 学生考试 | `app/student_api.py` 的既有考试投影 | 快照中保留图文，插图权限遵循该考试访问 |
| 教师详情 | `App.vue`；`BankManager.vue`；`OCRWorkbench.vue` | 共用图文展示、刷新不丢图、原页权限独立 |
| 学生题目 | `StudentExams.vue`；`PracticeWorkbench.vue`；`ReviewWorkbench.vue` | `visual-readers.test.js`逐入口验证快照交给共享展示组件；集成验证学生练习、错题回读与资源授权 |
| 诊断与聊天引用 | `DiagnosisWorkbench.vue`；`app/agent` 的题目可见性/投影 | 展示现有题目时保留图文；不宣称文本模型理解图片 |

测试分层：`tests/test_ocr_fidelity.py`负责真实供应商响应、内容合同、迁移及资产清理；`test_ocr_fidelity_integration.py`负责四题提取、导入、旧客户端编辑、Agent投影、分享、冻结考试/练习及错题权限；`visual.test.js`、`visual-readers.test.js`、`ocr-formula.test.js`、`ocr.test.js`及诊断测试负责渲染、逐入口传递和编辑状态；浏览器完成真实原页图表核对、四题导入、正式题库回读和双窗口冲突。

实现细节：资产归属以 `question_assets` 记录来源证据与原始几何，以题目/快照图文块保存绑定及顺序；不增加会删除历史引用的自动清理任务。私有 UUID PNG 完整写入后才提交可读引用，事务或保存点回滚会移除本次新增文件。旧快照不主动补空字段，避免改变历史内容散列。公式完整匹配保留确切字符范围，防止把行尾 `Mo` 的显示格式错误套用到行首 `MoS₂`。
