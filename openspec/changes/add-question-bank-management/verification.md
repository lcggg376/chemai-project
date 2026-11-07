# 题库管理实施与验收记录

日期：2026-11-07。变更：`add-question-bank-management`。本记录只依据本次执行结果，测试和浏览器使用随机临时数据库，不迁移正常业务库，不读取或记录真实模型密钥。

## 范围与基线

已阅读 24 号文档题库 CRUD、考试生命周期及两层向量检索设计。用户 apply 时追加 `/exam-banks`、`/api/banks`、题目排序及同年级分享，并确认分享只读；已同步 proposal、specs、design、tasks。考试状态机、向量服务、OCR、组卷及导出不在本次四项实现清单内。

实施前：后端 `python -m pytest -q` 为 **340 passed，51.79 秒**；公式 Node 测试 **3 passed**；Vite 构建 **通过，1.70 秒**。沙箱首次禁止启动 esbuild，正常授权构建环境重试后通过。原 head 为 `0002`，新增 `0003`，既有迁移文件未修改。

第一轮新功能完整回归：**360 passed，113.43 秒**。后续增加边界专项，最终结果待本记录末节更新，不能据阶段通过数提前完成所有验收。

## 代码核对

| 需求 | 旧实现 | 当前变更 |
|---|---|---|
| 多个题库及列表 | 基础 API、平铺个人题目 | 复用题库实体，新增元数据、真实成员数量及创建时间、独立 Vue 管理组件 |
| 加入和移除 | 每题单一 bank_id | 独立所有者、多对多成员、批量整批校验与回滚、删除文件夹保留题目 |
| 调整顺序 | 无用户排序 | 追加末尾、上移/下移、跨页位置、顺序版本冲突检查 |
| 分享 | 无 | 同校且共同任教年级的指定有效教师，只读授权及撤销，每次读取重新校验 |
| 页面及接口 | `/workbench`、`/api/exam-banks` | 新 `/exam-banks`、`/api/banks`，旧路径兼容，个人工作台权限保持本人范围 |
| 数据兼容 | `0002`，题目依赖题库确定教师 | `0003` 回填独立所有权及成员，兼容字段可空，降级前拒绝不可表示状态 |

## 浏览器证据

独立服务由 `.tools/verification/banks_acceptance.py` 启动于 8012，含合成教师与教学数据，不是默认业务服务。

- **B01**：直接打开 `/exam-banks`，未登录显示现有登录表单，教师登录后进入管理界面。
- **B02**：创建“高一化学期中题库”“高二有机化学题库”，列表显示 0 道题目及创建时间，名称和描述保存后回读。
- **B03**：选中两道题加入 A，再加入 B；观察 A/B 各有两道，题目实体仍为 25。A 内首题下移，页面显示顺序 #24、#25，分享接收者读取相同顺序。
- **B04**：向同年级测试教师授予只读分享，接收者“分享给我”可读题干、答案、解析、四维说明及顺序，只有查看详情按钮，无编辑/排序/成员操作；创建者撤销后授权列表为空。
- **B05**：全选当前页显示已选 20 道，切换下一页显示已选 0 道；移除确认取消后仍可确认原选择；确认只移除当前文件夹关联。
- **B06**：删除 B 对话框明确显示名称、2 道题目及“仅删除文件夹，题目保留”，取消不删除；确认后文件夹消失。在解除基础文件夹剩余关联后，未分类显示 #24、#25，出题历史仍有 25 题且包含这两道。
- **B07 安全预览**：保存包含 `<img src=x onerror=alert(1)>` 的解析后打开题库详情，解析以字面文字显示，详情中 img 元素数为 0；同时可见化学下标、正确答案、解析及四维说明。
- **B08 窄屏**：430×900 下检查文件夹、筛选、选择和操作；innerWidth=430，document.scrollWidth=415，无阻碍操作的横向溢出，截图见 banks-mobile.png。
- **B09 故障恢复**：独立验收服务器注入批量请求 503，页面提示受控错误，已选 1 道仍保留、未显示成功；修复后回归确认原 20 张卡片仍可见且所选 checkbox 为 true。清除故障后原选择重试成功并归零。此故障机制只在 `.tools` 验收服务中，生产代码无测试后门。
- **B10 草稿保护**：编辑解析后浏览题库，再尝试编辑另一题并取消，回出题页仍保留原文字；保存请求受控 404 时解析不丢、失效目标清空，目标列表可重新选择；随后保存并从题库详情回读修改内容。
- **B11 乱序与身份**：对一个文件夹成员查询注入 2 秒延迟，快速切回全部题目，迟到响应后仍为全部题目/20 张当前页卡片。注入列表 401 后回到登录，卡片和选择控件均为 0。修复刷新中未捕获请求错误后重新构建、重载并重复 401 验证，新增未捕获错误为 0。
- **B12 排序和分享最终回归**：最终构建中下移首题，重新登录接收者可见 #24、#25 相同保存顺序、编辑按钮数 0；创建者撤销后重新登录接收者，“分享给我”无题库且题目卡片为 0。创建对话框输入后取消，不产生文件夹。

截图：`.tools/verification/banks-shared-detail.png`、`banks-mobile.png`、`banks-readonly.png`、`banks-management-final.png`（同目录，均为独立验收数据，无真实密钥）。浏览器自动化标签页被会话清理后，改用同一标签页分别登录合成创建者和接收者继续核验；未将中断操作算作完成证据。

## 自动化证据索引

- `tests/test_banks.py`：文件夹 CRUD/元数据/多页检索、成员计数/未分类/删除保留、组合筛选/分页、批量幂等/边界/混合越权/故障回滚、排序版本、同年级分享/资格变化/只读权限、全路由身份、实体引用保护及数据库约束。
- `tests/test_migration_0003.py`：带完整引用旧库升级及数据快照、模式无差异、往返、不可表示状态降级拒绝、表替换故障和提交前外键异常回滚、多教师回填。
- `tests/test_migration_0002.py`：继续验证 0002 的六项约束兼容与事务；用当前模型构造数据后降至旧版本，按实际旧表快照验证，目标明确为冻结的 0002，不使用新模型字段查询旧库。
- 既有 `test_workbench.py`、`test_workbench_acceptance.py`、`test_audit_regression.py` 及其他角色/学习链测试作为回归；仅将旧非空文件夹删除预期调整为新规格，题目实体引用删除仍为 409。

## 最终状态

最终应用后端 `python -m pytest -q --tb=short`：**373 passed，117.06 秒**，仅有既有 Starlette/AnyIO 弃用提示。新增题库与迁移专项最近一次为 **33 passed，12.80 秒**；前端最终 Vite 构建 **通过，1.38 秒**，JS 410.86 kB / gzip 127.68 kB。浏览器使用最终构建完成 B11/B12 回归。

最终公式测试 3 passed，本地配置 8 项合成检查通过；OpenSpec 严格校验、git diff --check 及本次新增规划/源码空白检查均通过。30/30 项任务完成，41 个场景的证据见下表。主规格同步和归档作为后续独立操作，本轮未执行；正常业务库未迁移。

## 逐场景验收映射

下表将全部 41 个场景对应到本次实际执行的接口/迁移测试或浏览器证据；自动化位于 test_banks.py、test_migration_0003.py 及既有工作台回归中。预设及实体引用保护由接口和数据库测试验证，界面只提供相应受控入口，不虚称浏览器点击了禁用按钮。

| 能力 | Scenario | 验证依据 | 结果 |
|---|---|---|---|
| question-authoring-workbench | 有效手动题目入库 | B02/B10；test_crud_and_isolation、test_nonchoice_contract、test_validation、test_entity_update_delete_and_preset、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-authoring-workbench | 无效字段或选项 | B02/B10；test_crud_and_isolation、test_nonchoice_contract、test_validation、test_entity_update_delete_and_preset、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-authoring-workbench | 创建目标题库 | B02/B10；test_crud_and_isolation、test_nonchoice_contract、test_validation、test_entity_update_delete_and_preset、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-authoring-workbench | 保存目标与多文件夹关联 | B02/B10；test_crud_and_isolation、test_nonchoice_contract、test_validation、test_entity_update_delete_and_preset、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-authoring-workbench | 保存目标已经删除 | B02/B10；test_crud_and_isolation、test_nonchoice_contract、test_validation、test_entity_update_delete_and_preset、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-authoring-workbench | 手动和 AI 出题均可回顾 | B06；test_search_pagination_history、test_member_search_pagination_and_all_uniqueness、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-authoring-workbench | 文件夹变化不改变历史 | B06；test_search_pagination_history、test_member_search_pagination_and_all_uniqueness、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-authoring-workbench | 同校他人或跨校对象 | test_crud_and_isolation、test_draft_credential_rejection、test_database_ownership_constraints、test_save_deleted_target_and_readonly_workbench、原工作台全路由权限矩阵 | 通过 |
| question-authoring-workbench | 伪造来源或审核状态 | test_crud_and_isolation、test_draft_credential_rejection、test_database_ownership_constraints、test_save_deleted_target_and_readonly_workbench、原工作台全路由权限矩阵 | 通过 |
| question-authoring-workbench | 未分类题目仍隔离 | test_crud_and_isolation、test_draft_credential_rejection、test_database_ownership_constraints、test_save_deleted_target_and_readonly_workbench、原工作台全路由权限矩阵 | 通过 |
| question-bank-management | 从工作台进入管理 | B01/B03/B06；test_membership_counts_remove_and_delete_preserve、test_member_search_pagination_and_all_uniqueness | 通过 |
| question-bank-management | 一题属于多个文件夹 | B01/B03/B06；test_membership_counts_remove_and_delete_preserve、test_member_search_pagination_and_all_uniqueness | 通过 |
| question-bank-management | 无文件夹的题目 | B01/B03/B06；test_membership_counts_remove_and_delete_preserve、test_member_search_pagination_and_all_uniqueness | 通过 |
| question-bank-management | 创建和改名 | B02/B12；test_bank_crud_metadata_and_legacy、test_bank_search_pages | 通过 |
| question-bank-management | 非法字段和伪造所有者 | B02/B12；test_bank_crud_metadata_and_legacy、test_bank_search_pages | 通过 |
| question-bank-management | 多页文件夹检索 | B02/B12；test_bank_crud_metadata_and_legacy、test_bank_search_pages | 通过 |
| question-bank-management | 文件夹内组合筛选 | B07/B08；test_member_search_pagination_and_all_uniqueness；loadRows 的独立 rowFailed 状态防止错误冒充空库 | 通过 |
| question-bank-management | 分页和空结果 | B07/B08；test_member_search_pagination_and_all_uniqueness；loadRows 的独立 rowFailed 状态防止错误冒充空库 | 通过 |
| question-bank-management | 完整安全预览 | B07/B08；test_member_search_pagination_and_all_uniqueness；loadRows 的独立 rowFailed 状态防止错误冒充空库 | 通过 |
| question-bank-management | 批量加入及重复提交 | B03/B09；test_bulk_invalid_and_rollback、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-bank-management | 一次请求含无效题目 | B03/B09；test_bulk_invalid_and_rollback、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-bank-management | 加入范围不合法 | B03/B09；test_bulk_invalid_and_rollback、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-bank-management | 移除与取消 | B05/B06；test_membership_counts_remove_and_delete_preserve、test_bulk_invalid_and_rollback | 通过 |
| question-bank-management | 重复移除及整批校验 | B05/B06；test_membership_counts_remove_and_delete_preserve、test_bulk_invalid_and_rollback | 通过 |
| question-bank-management | 删除非空文件夹 | B06；test_entity_update_delete_and_preset、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-bank-management | 取消或删除预设文件夹 | B06；test_entity_update_delete_and_preset、test_membership_counts_remove_and_delete_preserve | 通过 |
| question-bank-management | 全路由身份与对象权限 | B11；test_all_bank_routes_permissions、test_expired_disabled_new_routes、test_relationship_failure_is_atomic、test_concurrent_add_and_delete_version、test_concurrent_target_loss_rolls_back | 通过 |
| question-bank-management | 写入中途失败 | B11；test_all_bank_routes_permissions、test_expired_disabled_new_routes、test_relationship_failure_is_atomic、test_concurrent_add_and_delete_version、test_concurrent_target_loss_rolls_back | 通过 |
| question-bank-management | 并发重复加入 | B11；test_all_bank_routes_permissions、test_expired_disabled_new_routes、test_relationship_failure_is_atomic、test_concurrent_add_and_delete_version、test_concurrent_target_loss_rolls_back | 通过 |
| question-bank-management | 当前页选择与切换 | B05/B08/B09/B11；当前页20/清空0、失败保留卡片与选择、延迟响应及401恢复 | 通过 |
| question-bank-management | 操作失败或身份失效 | B05/B08/B09/B11；当前页20/清空0、失败保留卡片与选择、延迟响应及401恢复 | 通过 |
| question-bank-management | 快速切换和窄屏 | B05/B08/B09/B11；当前页20/清空0、失败保留卡片与选择、延迟响应及401恢复 | 通过 |
| question-bank-management | 有引用数据升级 | test_data_upgrade_roundtrip_and_schema、test_multi_teacher_backfill、test_downgrade_refuses_unrepresentable_state、test_upgrade_failure_rolls_back、test_0003_foreign_key_check_failure_is_atomic | 通过 |
| question-bank-management | 迁移失败及降级保护 | test_data_upgrade_roundtrip_and_schema、test_multi_teacher_backfill、test_downgrade_refuses_unrepresentable_state、test_upgrade_failure_rolls_back、test_0003_foreign_key_check_failure_is_atomic | 通过 |
| question-bank-management | 共享引用的内容更新 | B10；test_entity_update_delete_and_preset、既有 workbench 审核/来源测试 | 通过 |
| question-bank-management | 实体删除和引用保护 | B10；test_entity_update_delete_and_preset、既有 workbench 审核/来源测试 | 通过 |
| question-bank-management | 调整后重新读取 | B03/B12；test_reorder_version_and_append、test_reorder_across_pages、共享只读写入矩阵 | 通过 |
| question-bank-management | 顺序冲突和只读限制 | B03/B12；test_reorder_version_and_append、test_reorder_across_pages、共享只读写入矩阵 | 通过 |
| question-bank-management | 分享与撤销 | B04/B12；test_sharing_readonly_revoke_and_grade_change、test_sharing_invalid_recipients_and_revoke、test_shared_eligibility_is_rechecked、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-bank-management | 年级资格与有效性变化 | B04/B12；test_sharing_readonly_revoke_and_grade_change、test_sharing_invalid_recipients_and_revoke、test_shared_eligibility_is_rechecked、test_save_deleted_target_and_readonly_workbench | 通过 |
| question-bank-management | 原题目权限不扩大 | B04/B12；test_sharing_readonly_revoke_and_grade_change、test_sharing_invalid_recipients_and_revoke、test_shared_eligibility_is_rechecked、test_save_deleted_target_and_readonly_workbench | 通过 |
