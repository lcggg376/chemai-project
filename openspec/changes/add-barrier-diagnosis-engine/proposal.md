## Why

学生完成考试后需要知道知识掌握与薄弱原因，并获得可执行建议和练习。当前只有作答模型和旧三维画像，缺少自动诊断、可验证规则及可视化报告。

## What Changes

- 根据用户2026-11-07新需求，新增四类错因 concept/calculation/reading/forgetting；旧 concept/reading/expression 字段和JSON保持兼容，不把表述错误强行映射为计算错误。
- 依据PRD M8扩充中的22个主题建立受条件约束的YAML规则库、正反例、规则和LLM置信度融合，核心放在 `chemai-backend/app/services/diagnosis.py`。
- 完成已有已判分考试记录后，事务内登记持久任务，后台自动分批诊断；提供学生本人完成入口与报告、教师手动补跑/复核入口。
- 计算逐知识点正确率、样本量、趋势、强弱项，生成具体建议与权限内题库推荐；在 `/diagnosis` 展示知识掌握热力图、四类错因与证据。
- 保留教师配置、整体画像覆盖、审计、分页、历史、权限及安全公式渲染。
- 不实现作答录入、自动批改、完整考试发布生命周期、学习计划、练习作答批改或通知；完成入口只接收已存在且已判分完整的考试记录，不接受客户端分数。

## Capabilities

### New Capabilities

- `learning-barrier-diagnosis`: YAML规则、四类融合、掌握分析、建议推荐、持久证据与教师复核。
- `exam-diagnosis-automation`: 考试完成触发、持久队列、租约恢复、幂等和逐批进度。
- `teacher-diagnosis-workbench`: 教师及学生本人诊断报告、知识热力图、错因详情和历史。

### Modified Capabilities

无；扩展独立功能，保留旧三维数据和原接口。

## Impact

FastAPI新增诊断路由、`app/services/diagnosis.py`、YAML文件、兼容迁移与后台任务；Vue新增诊断页面和学生受限入口。使用现有LLM_*配置，新增PyYAML安全解析依赖。不修改0001–0003或正常业务库。
