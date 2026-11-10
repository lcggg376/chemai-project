# 七工具验收记录

日期：2026-11-10。按用户最新明确列出的七项工具实施；原九项规划中的考试列表、文档/DOCX导入和完整教师聊天界面已从本次范围移出。未修改29号设计原文，未增加独立知识条目。

## 验收环境与方法

- 所有数据库由pytest tmp_path创建，自动迁移至0012；无测试读取或升级正常业务库。
- Provider、搜索、Embedding使用httpx.MockTransport验证真实HTTP参数/返回协议；Chroma使用实际1.5.9 PersistentClient，存储在临时私有目录，不下载模型。
- 未发送真实供应商请求，未读取后端密钥；本次外部服务的真实生成质量、搜索覆盖和Embedding语义质量未验收。
- 仅后端工具/API及固定组件合同发生本次变更，不新增前端界面。本次未以浏览器截图声称完成教师聊天或内联工作台界面。

## 场景映射

| 工具/边界 | 已验证场景 |
|---|---|
| 工具目录 | 七项完整、严格输入及结果schema、29号限次、Teacher/Tutor、学生/家长拒绝、身份/approve参数不可自填 |
| search_exam_bank | 知识点/难度/题型组合、中文标签、字面%_、未知年份不猜、私有与共享只读、撤销后新搜索/缓存回放/历史脱敏 |
| 题目向量 | 真实本地Chroma + 模拟Embedding HTTP、授权候选ID约束、只嵌入题干/选项/知识点、旧题干修改后重建、无配置能力状态 |
| web_search | 实际适配器HTTP请求合同、真实来源结构、400字符上限、摘要缺服务保留来源、缺搜索不伪造、多个聚合服务URL去重与部分故障 |
| generate_questions | RAG参考进入受限提示、公式规范化、部分成功保留、生成不增正式题目、本人原题重复拒绝、条件不匹配拒绝、共享原题禁止变式 |
| show_exam_workbench | 固定组件/站内路径、同名库候选、显式草稿/默认最新草稿回读、浏览器未提交状态unknown、不自动生成或保存 |
| list_banks | 本人题数/创建时间/总数、多页next_offset、原业务API后续分页、不混入他人对象 |
| save_to_bank | 准备不写题库、warning必须教师复核、blocked拒绝、改稿使旧确认失效、同名澄清、明确新建库、取消、本人已有题关联、来源ai固定、并发确认/重放不重复 |
| delete_bank | 非空库删除保留题目和考试引用、系统库拒绝、他人/共享对象拒绝、成员变化冲突、过期不执行、确认重放不重复删除 |
| 运行恢复 | 持久限次、规范参数去重、别名call_id异内容409、未知中断in_progress不重做、跨账号404、过期运行409、撤销JWT401、模型返回时账号禁用不保存迟到草稿 |
| 兼容性 | 原学生注册表/运行、原出题工作台、原题库接口；保存后的题目仍可正常删除（草稿引用SET NULL） |
| 迁移 | 空库升级、原学生迁移测试含旧业务记录升级/回退/再升级、Alembic模式检查及PRAGMA foreign_key_check |

## 执行结果

- `python -m pytest tests/test_question_bank_tools.py -q --tb=short`：17 passed（25.02秒）。
- `python -m pytest tests/test_question_bank_tools.py tests/test_student_migration.py tests/test_models.py -q -x --tb=short`：43 passed（35.95秒，当时工具测试16项；后来追加多路搜索测试并通过）。
- `python -m pytest tests/test_agent.py tests/test_workbench.py tests/test_banks.py -q`：59 passed（56.59秒）。
- 最后调整多路搜索参数检查和确认审计后，重跑对应多路搜索/并发保存用例：2 passed（3.33秒）。
- `openspec validate add-agent-question-bank-tools --strict`：通过。
- `git diff --check`：通过；Git仅提示已有文件LF/CRLF规范化，不存在差异空白错误。
- `python -m pytest -q`：681 passed、1 skipped（656.80秒）。全量开始收集后追加的多路搜索用例已由上述17项专项及最终2项复查单独覆盖。
- 唯一告警为原有Starlette/anyio BlockingPortal弃用提示；没有失败。

## 部署注意

新增迁移0012和chromadb依赖；业务库保持原版本，部署前需显式备份并升级。搜索、模型、Embedding配置和七项完整输入/返回示例见 `chemai-backend/docs/agent-question-bank-tools.md`。索引采用查询时当前SQL快照自修复，保存后同步失败与正式保存回执分开；缺配置时关键词检索和既有工作台仍可用。
