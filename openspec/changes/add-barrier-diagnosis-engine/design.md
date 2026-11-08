## Context

用户在apply阶段明确采用四类原因、考试完成自动触发、练习推荐和知识热力图，授权补齐原文未给出的YAML字段与融合公式。22条主题位于PRD M8扩充而非26正文；原26仍是三维分类。本次新需求优先，旧三维Enum/JSON/接口不破坏。父目录文档路径不存在，使用工作区4.产品设计对应文件。

## Goals / Non-Goals

**Goals:** 自动处理已有完整已判分考试记录；四类可追溯诊断；教师和学生本人报告；权限、兼容迁移、幂等和恢复。

**Non-Goals:** 不录入或自动批改答案、不新建完整考试发布/计时系统、不生成学习计划或通知。完成事件只接受已有服务器判分数据，不让学生提交is_correct或分数。

## Decisions

1. 核心服务 `app/services/diagnosis.py`，路由 `app/diagnosis_api.py`，规则 `app/diagnosis/chemistry_misconceptions.yaml`；PyYAML safe_load加严格schema、规则唯一ID、正反例与正则校验，不执行YAML或动态表达式。规则22个按4/4/4/4/4/2六模块归档，限制知识点和学生错误表达，否定/正确句排除。原PRD中氧化还原称谓和消去条件等不严谨描述按限定语境纠正，不把笼统断言作为普适科学规则。氧化定义依据 https://goldbook.iupac.org/terms/view/O04362 、还原定义 https://goldbook.iupac.org/terms/view/R05222 。
2. 四类reason_type为concept/calculation/reading/forgetting；新结果独立保存，旧BarrierType.expression与三维barrier_profile保持原样，不推断映射。未知类型为null，遗忘需本知识点至少两次前序正确证据，计算需过程或明确算错证据。历史只取当前记录之前、不超过5条，不跨学生或超出教师管理考试。
3. 置信度融合版本fusion-v1：规则0.4、模型0.6，同类型累加加权置信度；不同类型各自投票，胜者得分即confidence而非归一化概率；平票未知。单来源保留原confidence；纯规则最高0.69。规则置信度0.5–0.7，高>=0.8、中>=0.7、其他低；冲突/截断/降级需复核。此算法是本次明确设计，不声称来自26原文或代表实测准确率。
4. 当前已有StudentAnswer/is_correct/score、ExamRecord、考试题目snapshot。新增AnswerDiagnosis（每答唯一、来源指纹、规则/模型/final结构和算法版本）、DiagnosisJob（record+source唯一、进度、租约、错误状态）、DiagnosisConfig（每教师唯一）、DiagnosisEvent（追加审计）；ExamRecord追加completed_at；Student追加diagnosis_profile四维、diagnosis_revision和diagnosis_origin。旧字段完全保留。迁移0004只追加，阻止有新增诊断/任务/完成状态时有损降级。
5. POST `/api/diagnosis/records/{record_id}/complete`：本人学生或有权教师，全部题目已存在合法判分才允许；不收客户端成绩。完成时间与pending任务同事务提交。after-commit唤醒生命周期worker；worker每次取10答、外部调用并发<=5，不持有DB锁等待模型，短事务校验令牌/来源/当前教师资格后写结果并重算画像。数据库任务租约180秒，过期可回收。显式重试失败，网络错误不伪造成功；相同来源重复完成返回原任务。为未来判分系统提供同一登记函数，不能仅靠数据库ORM hook猜测“完成”。
6. API包含classes、exams、records、records/{id}/report、jobs/{id}、jobs/{id}/retry、run-llm/{record_id}、barrier/{class_id}/{paper_id}、students/{student_id}、history/{student_id}、config/{teacher_id}、override/{student_id}、class/{id}/stats、class/{id}/kp/{kp}，前缀/api/diagnosis。教师仅管理本人试卷及任教班级原始证据，学生仅本人完成记录，家长403。401/403/404/409/422分别对应认证/角色/对象/版本或未判分完成/输入错误；GET不触发模型。
7. 知识掌握=已判分正确数/已判分总数，按快照标签去重，较好>=0.8、薄弱<0.6、其他发展中；无样本null，单样本显示证据少。四类画像按有效错因计数归一化，未知不进入分母，主导并列为null。作答指纹改变则旧结果失效，不计当前统计。当前考试与累计历史独立显示。
8. 推荐从考试教师有权题库选择，已审核、精确标签交集、排除原题，按知识点覆盖/难度/ID稳定排序最多6题；无题不虚构。推荐题快照/依据随报告展示，学生不返回未练习推荐题答案解析，也不开放学生题库查询。具体建议按原因和知识点构造，模型建议经现有化学规则审核。
9. 教师阈值concept3/calculation3/reading2/forgetting3/mastery3，1–20整数；按同知识点连续表现控制提示不重写置信度。四类整体覆盖为one-hot教师决定、原因必填、expected_revision CAS，审计前后值，较新教师决定优先。旧三维不重写。自动任务在覆盖之后创建且有新增有效结果时才允许重聚合；空运行不清覆盖。
10. Vue新增DiagnosisWorkbench：教师选择班级/考试/学生记录，学生仅本人记录；热力图提供文字等价、样本量和趋势，四类分布/依据/练习/历史/复核。App允许学生只进入diagnosis，不放行出题题库。自动进度轮询、卸载停止、请求代次隔离、401清理与弹窗焦点沿用已有模块。不添加图表依赖，CSS/SVG即可。

## Risks / Trade-offs

- 完整考试作答/判分尚未实现 → 本期提供真实完成事件入口和明确前置校验，隔离测试库演示；不假装已有答题页面。
- 规则与模型判断有误 → 每条正反例、有限置信度、未知与教师覆盖；不得把自报confidence声称为科学准确率。
- 模型间歇失败 → 脱敏失败码、规则降级、持久任务与显式重试；服务重启可恢复过期任务。
- 旧三维与新四维不可等价映射 → 并存存储与显式legacy标识，旧字段值和原接口保持。
- 队列并发与源变化 → 数据库唯一约束、原子抢占、租约令牌、提交前复检；不共享跨线程Session。

## Migration Plan

保留0001–0003，新增0004；先在独立库全新升级和0003副本验证数据保留/结构检查，不自动升级正常业务库。有新诊断或任务时拒绝有损降级。完成后全套后端测试、前端测试/构建、真实LLM与浏览器分别验收，只有证据齐全才勾选任务。
