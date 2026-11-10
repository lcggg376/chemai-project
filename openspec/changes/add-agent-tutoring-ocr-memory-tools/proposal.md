## Why

现有学生 Agent 已有持久对话和基础辅导策略，教师已有 OCR 工作台与诊断工具，但缺少统一、可验收的内容辅导工具和文档定义的记忆读取入口。将本期能力接入已有授权、审核与正式证据链，可补齐“辅导→读取最新正式学情”和“扫描→批改→教师确认入库”。

## What Changes

- 按用户清单提供6项内容辅导工具：chemistry_tutor、simulate_experiment、balance_equation、explain_concept、draw_molecule、step_by_step_solve。复用原学生入口和受限工具运行，明确分步引导、化学式校验与教学模拟标记；draw_molecule 只返回文字描述。
- 提供 scan_answer_sheet、grade_handwriting、extract_formula，接入已有私有材料、版本及 OCR 任务状态。按用户补充决定，增加 save_grading_results 正式保存工具/审批入口：已逐题核对的范围仍需教师明确确认，复用原正式保存、诊断触发和修订审计。
- 按用户最新决定，撤回update_student_profile及聊天驱动的辅导画像存储，改为29号§3.7/§9的memory_student_get、memory_teacher_get：读取有权学生最近5条有效诊断/当前学习计划和教师已保存偏好。每次请求查询正式学生档案，长期记忆仅从真实业务数据同步，写失败不阻塞主流程。
- 保留原清单中的summarize_session作为有来源的会话摘要功能，摘要不写入学生画像或长期学生记忆；generate_parent_report和weekly_digest保持只生成预览，不自动发布或通知。
- 为全部工具定义严格参数/返回、角色/限次、授权范围、模型失败和幂等语义；兼容原 chemistry_tutor、simulate_experiment 的 query 调用以及旧 ReAct/SSE、OCR 助手、周报和正式诊断行为。
- 完成必要的学生分步状态/摘要入口和教师 OCR 确认卡集成、隔离端到端验收、兼容存储迁移与部署文档；不建设完整教师聊天平台。

## Capabilities

### New Capabilities

- `agent-tutoring-content-tools`：六项内容工具、苏格拉底步骤、角色边界、方程式保守校验及流式输出兼容。
- `agent-ocr-tool-workflow`：三项 OCR 工具及已确认增加的正式保存入口、私有证据引用、持久任务和教师审批。
- `agent-tutoring-memory-reports`：文档定义的学生/教师记忆读取、独立会话摘要、家长报告预览和按角色授权的完整周摘要。

### Modified Capabilities

无。现有主规格仅有出题工作台及题目审核；复用其审核服务而不改变原审核承诺。本次兼容前几次尚未归档的 Agent、OCR、学生及家长端变更，相关回归列入任务。

## Impact

- 后端重点为 `chemai-backend/app/agent/tools/`，学生注册表/运行时、教师分组注册表/API、Agent记忆、OCR共享服务和家长安全证据投影。
- 复用 AsyncSqliteStore、现有 Provider/预算、MinerU/百度OCR、四维规则审核、ToolAction/OCRAction 和站内页面；不新增真实模型或OCR供应商。需要的迁移在实施时重新确认head（当前0013），追加迁移且不自动升级业务库。
- 最小前端变更覆盖学生辅导步骤/总结和教师现有OCR确认卡；家长报告为受限预览合同，不新增自动推送或完整报表页面。
- 公开合同为原清单撤回update_student_profile后保留的12项、文档的2项记忆读取工具和已确认的正式保存入口，共15项。不引入原文六个独立专项工具名、五个浏览器工具、文件执行工具、新知识条目、分子图片/三维渲染或家长报告发送工具。正式画像更新由既有诊断/学习业务维护，不新增聊天写画像工具、辅导画像表或“保存为画像”按钮。
