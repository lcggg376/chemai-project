# 学生障碍诊断

## 使用

停服备份原数据库后，运行根目录 `./start-workbench.ps1`，脚本会构建 Vue 并迁移到 `0004`。打开 `/diagnosis`，使用现有教师或学生账号登录。教师选择班级、考试和记录；学生仅看到本人记录。没有作答时显示真实空态。

本期接入已有服务器判分的 `ExamRecord/StudentAnswer`，完整考试发布、作答录入和自动批改页面尚未实现。全部试卷题目已有合法判分后，学生或有权教师点击“完成考试并自动分析”，或由未来批改流程调用完成接口。请求不接受客户端分数、答案正误或诊断结果。仅录入一条答案不等于考试完成。

完成后后台自动处理全部错题，页面轮询进度；刷新后读取持久结果。教师可修改连续提示阈值、复核累计画像及查看审计历史。学生无教师修改入口，推荐练习不返回答案或解析。

## 隔离演示

以下命令只新建 `.tools/verification` 内指定的新库，已有路径会拒绝。不会读取 `DATABASE_URL` 指向的业务库。演示含6题本次记录、两次更早正确记录、旧三维画像和4道推荐题；完成后生成真实四类诊断。需要已安装后端依赖并构建前端。

```powershell
. .\.tools\env.ps1
. .\scripts\Import-LocalConfig.ps1
Import-ChemAILocalConfig -Path .\chemai-backend\.env
python chemai-backend/scripts/diagnosis_demo.py --database .tools/verification/diagnosis-demo.db --port 8002
```

打开 `http://127.0.0.1:8002/diagnosis`。仅演示账号为 `diagnosis-teacher`、`diagnosis-student`，演示密码为 `Diagnosis-QA-2026!`，脚本只监听127.0.0.1。重复演示请选择新的数据库文件名，勿将演示账号用于业务库。未配置 LLM 时仍显示规则降级/未知及复核提示，不伪造真实模型结果。

## API 契约

所有 API 前缀 `/api/diagnosis`，要求现有 Bearer JWT。教师仅可管理本人试卷、任教班级；学生只可访问本人已完成报告；家长本期403。对象越权404；未完成/未完整判分/版本冲突409；非法输入422。GET不发起模型调用。

| 方法与路径 | 用途 |
| --- | --- |
| GET `/classes`、`/exams?class_id=...`、`/records?paper_id=...` | 范围选择，offset/limit分页（上限100） |
| POST `/records/{id}/complete` | 空JSON对象；原子登记完成和任务，202返回job_id；来源相同幂等 |
| POST `/run-llm/{record_id}` | 教师对已有已判分记录补跑，复用完成登记 |
| GET `/jobs/{id}`、POST `/jobs/{id}/retry` | 进度与显式重试，重试请求为空JSON |
| GET `/records/{id}/report` | 掌握率、四类、置信度、建议、练习、逐题证据与状态 |
| GET `/students/{id}`、`/history/{id}` | 教师最新详情、分页历史；学生历史仅本人完成记录 |
| GET `/barrier/{class_id}/{paper_id}` | 班级分布、未知/并列、搜索/筛选与分页学生 |
| GET `/class/{id}/stats`、`/class/{id}/kp/{kp}?paper_id=...` | 班级总览和指定知识点统计 |
| GET/PUT `/config/{teacher_id}` | 本人阈值：concept/calculation/reading/forgetting/mastery，1–20整数 |
| PUT `/override/{student_id}` | reason_type、非空reason、expected_revision；CAS冲突409 |

配置默认3/3/2/3/3。覆盖将所选类型占比设为1、其他0，属于教师决定，不改原始成绩、逐题证据和模型置信度。配置/覆盖/重算追加审计；学生响应不包含教师内部审计原因。

## 规则与融合边界

核心为 `app/services/diagnosis.py`，规则为 `app/diagnosis/chemistry_misconceptions.yaml`。22条来自PRD M8主题，按六个模块组织；只认知识点条件内的明确错误表达或选中的干扰项，不把题干关键词视为学生迷思。YAML safe_load后检查唯一ID、字段、正则与置信度，每条有错误例和正确例。

四类：concept概念不理解、calculation计算错误、reading审题失误、forgetting知识遗忘。遗忘需同知识点至少两条前序正确作答；计算需过程或明确运算错误线索。无依据保持未知。

`fusion-v1` 是本次补齐的可测试设计，并非26号文档已有公式或实测准确率：规则权重0.4、LLM权重0.6，同类加权相加，异类分别投票，胜者得分为置信度，平票未知。0.6规则+0.9同类模型=0.78；冲突时模型胜者=0.54且复核。单来源保留其置信度，规则最高0.69。>=0.8高、[0.7,0.8)中、其余低。分类计数占比与置信度分开。

模型使用现有LLM_API_KEY/LLM_BASE_URL/LLM_MODEL，45秒超时、temperature0.3、严格JSON和枚举/有限数值检查。题目、作答和历史作为不可信数据；生成理由与建议经现有四维化学审核，硬拦截不发布。规则审核覆盖有限，诊断保留低置信和复核标记，教师应核对证据。

掌握率按考试快照标签去重后计算正确数/实际判分数；>=80%较好、<60%薄弱，其余发展中；单样本提示样本少。未考察知识点不画成0分。推荐从考试教师权限内、已审核且标签匹配的题库选择最多6题，排除本次原题；无候选不虚构。

## 持久执行与迁移

完成时间和持久任务同事务写入。应用生命周期worker每批最多10条、进程共享线程池最多5个模型调用；自动持续直到全部处理，模型I/O期间不持有写事务。180秒租约可在重启后回收；短事务复检令牌、来源、完成状态与教师资格，异常回滚结果和画像。状态为pending/running/completed/partial/failed；证据不足是未知，调用失败可显式重试，成功结果复用。

0004仅追加新表、四维字段和完成时间，保留0001–0003及旧concept/reading/expression字段和JSON；expression不强制转换为calculation。已有新诊断、任务、配置、审计、四维画像或完成状态时拒绝有损降级。上线前停服并完整备份SQLite库；本轮验收未迁移正常业务库。

来源指纹变化后逐题旧结果不计入当前统计，历史审计保留。较新教师覆盖通过版本保护，迟到任务不能抹除；只有之后新建的任务产生新增有效结果时才可重新聚合。无错题/空运行不会清掉教师决定。

测试与逐场景证据见仓库 `openspec/changes/add-barrier-diagnosis-engine/verification.md`。
