# 共享逻辑与 HTTP 路由边界

题目契约统一位于 `app/question_contracts.py`，包含 QuestionData、SaveData、GenerateData。审核失败关闭、入库前复核和赋值统一位于 `app/services/question_authoring.py`。出题 HTTP、练习、OCR 和 Agent 工具使用同一份实现，不从 `workbench.py` 路由模块借用领域类型或函数。

学生持久回复的来源授权回查、旧回复风险过滤和工具结果可见性位于 `app/services/student_visibility.py`，由学生历史 API、Agent 和持久任务共同使用。SSE 的恢复游标校验位于 `app/services/event_stream.py`，由学生与家长事件接口使用。

这次移动保留了原有验证、审核、权限和 HTTP 错误语义；没有新增数据库迁移或更改学生/教师确认边界。API 模块仍可暴露导入的名称以兼容已有调用，但新的消费者应直接导入共享模块。其他既有 API/服务耦合未在本次扩大重构。

`tests/test_module_boundaries.py` 在新解释器中验证共享模块不会装配相关 HTTP 路由，并检查应用代码不再从这两个路由模块导入共享行为；具体行为仍由出题、练习、OCR、Agent 和学生/家长回归验证。
