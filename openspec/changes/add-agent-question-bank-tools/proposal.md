## Why

教师现有出题和题库服务需要受控的Agent工具入口，复用权限和审核，避免模型直接写库。

## What Changes

- 按本次明确请求实现search_exam_bank、generate_questions、save_to_bank、show_exam_workbench、list_banks、delete_bank、web_search七项，核心放app/agent/tools/。
- 保留29号§3.2的三级检索、RAG生成、公式标准化、逐题审核、调用限次和删除审批；严格定义参数与结果。
- 提供教师JWT工具目录、持久工具运行/调用去重、草稿与确认API；不以学生身份执行教师工具。
- 原九项规划中的考试列表、导入（含已讨论DOCX）和完整教师聊天/UI不在本次七工具实施范围，后续另行规划；不是已实现功能。

## Capabilities

### New Capabilities

- `agent-question-bank-tools`：七工具合同、权限、检索、生成草稿、确认保存及审批删除。

### Modified Capabilities

无。保持原工作台、题库、OCR和学生Agent接口兼容。

## Impact

后端新增工具包及最小运行/草稿/动作存储和兼容迁移；复用Provider、审核、题库业务服务。题目语义检索使用显式配置的Embedding和私有ChromaDB，不恢复独立知识条目。仅隔离库执行开发验收，正常业务库不自动升级。
