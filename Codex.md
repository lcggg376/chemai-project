# ChemAI 项目信息

## 项目定位

ChemAI 是一个化学自适应学习平台，面向教师、学生和家长。

## 技术栈

- 后端：Python + FastAPI
- 前端：Vue3
- 数据库：SQLite

## 开发方式

通过与 Codex 对话逐步开发，按用户明确指定的任务推进。
项目代码、文档和本地数据均保存在当前工作目录 `G:\AGI\A-ChemAI-mvp` 下。

## 当前项目结构

- `chemai-backend/`：Python 后端，包含 `.venv/` 虚拟环境、FastAPI 入口 `main.py`、`app/models.py` 数据模型、JSON Schema、Alembic 迁移与测试。
- `DESIGN.md`：已有设计规范。
- `PRD-智辅化学-Agent产品需求文档.md`：已有产品需求文档。

## 当前进度

已初始化最小 FastAPI 骨架，根路径返回 `{"message": "ChemAI API is running"}`。
已实现 18 个 SQLAlchemy 模型，覆盖组织、三角色账户档案、题库、试卷、学生多次考试作答、诊断报告、错题与复习、亲子绑定；默认 SQLite 库 `chemai-backend/data/chemai.db` 已迁移至 `0001`。
已实现 python-jose JWT 登录、Argon2 密码哈希、教师／学生／家长角色与对象级权限，认证逻辑位于 `app/auth.py`，默认保护 API 的中间件位于 `app/middleware/auth.py`。
提供本地账号初始化命令、教师题库与考试基础信息管理、任教班级名单及可见学生学情摘要。前端、完整组卷／作答批改流程尚未实现，学生作答提供权限与本人考试记录守卫供后续接入。
启动服务前必须配置 `JWT_SECRET_KEY`（至少 32 字节）；无默认账号密码。后端测试、初始化和启动步骤见 `chemai-backend/README.md`。
Git 仓库已初始化，`.gitignore` 已排除虚拟环境、Python 缓存、`.env`、SQLite 数据库和本地工具安装文件。
已执行 `openspec init --tools codex` 初始化并刷新规格体系。

## Codex 开发工具

- OpenSpec CLI `1.10.0`：已在当前项目初始化，配置位于 `openspec/config.yaml`，Codex 入口为 `$openspec-propose`。
- Gstack `1.69.0`：使用本地源码包，通过 `setup --host codex` 安装。QA 技能实际名称为 `$qa`。
- Matt Pocock skills `1.2.3`：使用本地源码包注册并安装为 Codex 插件，代码审查入口为 `$mattpocock-skills:code-review`。
- 源码、便携依赖和安装验证脚本放在 `.tools/`；Codex 用户级技能和插件注册在用户的 `.codex/` 下。
- 在 PowerShell 中执行工具命令前，先运行 `. .\.tools\env.ps1`；用户级 PATH 未修改。
- 已检查：Node.js `24.22.1`、项目 Python `3.12.3`、Git `2.56.0.windows.4`。环境加载脚本优先使用后端虚拟环境，避免调用系统默认的 Anaconda Python `3.9.12`。
- 操作约定见 `AGENTS.md`。安装与验证记录见 `.tools/INSTALLATION.md`。
