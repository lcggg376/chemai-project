# 实施基线与发布入口

依据 `4.产品设计/29-Agent对话系统设计.md` §4～§12：四个角色为 Teacher、Student、Tutor、Parent；四层工具 Guard 依次是前置、限次、去重、审批。§12 列出一个 MCP 服务中注册的16项工具；本次不新增 MCP 服务。

## 现有工具目录（实施前）

- Student（19）：check_answer、chemistry_tutor、diagnose_weakness、draw_molecule、equilibrium_tutor、explain_concept、ionic_equation_tutor、lookup_question、memory_student_get、organic_tutor、periodic_law_tutor、recommend_practice、redox_tutor、simulate_experiment、step_by_step_solve、stoichiometry_tutor、summarize_session、web_search、weekly_digest。
- Teacher（27）：assign_adaptive_practice、balance_equation、chemistry_tutor、delete_bank、diagnose_barrier、draw_molecule、explain_concept、extract_formula、generate_learning_plan、generate_parent_report、generate_questions、grade_handwriting、list_banks、memory_student_get、memory_teacher_get、save_grading_results、save_to_bank、scan_answer_sheet、search_exam_bank、send_learning_plan、show_diagnosis、show_exam_workbench、show_students、summarize_session、web_search、weekly_digest、weekly_report。
- Tutor（14）：balance_equation、chemistry_tutor、delete_bank、draw_molecule、explain_concept、generate_questions、list_banks、memory_student_get、save_to_bank、search_exam_bank、show_exam_workbench、simulate_experiment、summarize_session、web_search。
- Parent（4）：diagnose_barrier、memory_student_get、weekly_digest、weekly_report。

基线通过虚拟环境导入 `app.agent.tools.schemas()` 和 `app.agent.tools.teacher.catalog()` 取得，无数据库访问。

测试夹具发现：正式考试记录以 `(student_id, class_id)` 外键引用当前学生班级，有考试记录的学生直接转班会被 SQLite 拒绝。此变更不设计转班功能或更改考试记录约束；隔离夹具用无考试记录的学生验证现有可执行的班级变更，并保留有成绩学生的数据快照。

## 数据与发布入口

| 链路 | 现有入口 | 检查位置 |
|---|---|---|
| 学生顶层生成 | `app/agent/runtime.py::execute`、`provider.py::Model.stream` | 组装提示、最终内容发布前 |
| 内嵌辅导/总结/报告生成 | `tools/content_access.py::generate`、`tools/student.py::check_answer` | 模型返回后、结果落库前 |
| 教师领域工具 | `tools/teacher.py::execute`、`tools/common.py::Context.complete` | 调用与工具结果发布前 |
| 派生内容 | `tools/memory_reports.py::summarize_session`、`preview` | `SessionSummary`/`ContentPreview` 写入前 |
| 学生消息与事件 | `services/student_tasks.py::append`、`event` | text_delta/tool_result 持久化前 |
| 学生回读 | `student_learning_api.py::conversation`、`events`、`visible_tool` | 当前身份、来源与事件重放 |
| 家长对话 | `services/parent_assistant.py::process_one`、`append` | 生成发布前、绑定撤销重查 |
| 管理工具回读 | `agent/api.py::tool_run`、`teacher.py::visible_observation` | 当前身份、来源和历史授权 |
| 确认入口 | `tools/mutations.py::confirm`、`services/ocr_agent.py` | 复用动作ID、版本、确认及幂等规则 |
