# 单镜像部署

前端由 Node 24 构建；运行镜像只保留 Python 3.12、后端依赖和 Vue 静态资源。FastAPI 同时提供 API、页面和 SSE，无需额外前端进程。采用 Docker [多阶段构建](https://docs.docker.com/build/building/multi-stage/)和 Compose 的 [env_file](https://docs.docker.com/compose/how-tos/environment-variables/set-environment-variables/) 注入配置。

## 首次启动

需要能够运行 Linux 容器的 Docker Engine 和 Compose v2。在项目根目录执行：

```sh
cp .env.production.example .env.production
python -c "import secrets; print(secrets.token_hex(32))"
```

将生成的密钥填入本机 `.env.production` 的 `JWT_SECRET_KEY`。本项目没有名为 `SECRET_KEY` 的配置。模板不含真实凭证，也没有默认密码；`.env.production` 已被 Git 与 Docker 构建上下文忽略。不要将密钥填入 `.example` 或 Dockerfile，不要在共享日志中输出完整 Compose 配置。

填入所需模型和 OCR 配置后：

```sh
docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production up --build -d
docker compose --env-file .env.production ps
docker compose --env-file .env.production logs --tail=100 app
```

Windows PowerShell 可用 `Copy-Item .env.production.example .env.production` 代替 `cp`。本地已提供空白 `.env.production` 时直接编辑即可。**`--env-file .env.production` 不可省略**：服务的 `env_file` 负责注入容器配置，命令行参数负责 Compose 中必填 JWT、端口和绑定地址的插值。

容器先验证 JWT 配置，再执行 `alembic upgrade head`，成功后启动单个 Uvicorn 进程。新卷会建立数据库；迁移失败不会启动应用。当前迁移 head 为 `0017`；`0016` 新增 OCR 派生内容字段，`0017` 新增独立插图与题目默认空图文块，兼容旧题目和旧快照，不自动创建演示学校或账号。保持一个应用实例和一个 worker，不能直接横向扩展共享 SQLite、进程内预算与后台调度器。

默认主机端口为8000。教师入口为 `/workbench` 或 `/teacher/chat`，学生 `/student/login`，家长 `/parent/login`；根路径 `/` 返回 API 状态。健康检查检测应用 HTTP 存活，不验证外部模型/OCR 的可用性。

初始化真实账号请使用交互式 CLI，密码由终端隐藏输入：

```sh
docker compose --env-file .env.production exec app python -m app.cli --help
```

学校、班级、教师等命令见[后端账号说明](../chemai-backend/README.md#本地初始化账号)。不自动运行演示数据脚本。

## 配置与功能边界

- `.env.production.example` 列出应用实际支持的全部环境变量，以及动态 Provider 引用的密钥示例。额外变量须通过相应 JSON 中的 `api_key_env` 明确引用。
- `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 为主模型三项配置，出题、诊断、建议批改等共用它；为空时基础账户、题库和手工流程可用，模型功能按现有逻辑报告未配置。
- `AGENT_PROVIDERS_JSON` 只扩展 Agent 的兼容 Chat Completions Provider。`OPENAI_API_KEY`、`DEEPSEEK_API_KEY` 本身不会被主模型自动读取；Anthropic 等原生协议也不会仅靠新增 Key 自动接入。
- Embedding 和搜索适配器是可选项。未配置 Embedding 时不启用向量检索；搜索接口契约和范围见原 Agent 文档。
- OCR 需要百度 Key、Secret 及账号已开通的 `doc_analysis`、公式识别能力；建议批改还需要主 LLM。默认镜像没有 MinerU 4.x 可执行文件和模型；PDF 使用现有逐页百度兜底。需要 MinerU 时，另外构建含隔离 Linux CLI/模型的派生镜像，再设置 `MINERU_EXECUTABLE`。
- 默认绑定 `127.0.0.1:8000`。公网部署应在入口配置域名、HTTPS 与反向代理，SSE 路由关闭响应缓冲并允许长连接；此配置不申请证书或修改 DNS。需要直接开放端口时明确修改 `APP_BIND` 并配置主机访问策略。

## 持久化、升级与备份

命名卷 `chemai-data` 挂载至 `/app/chemai-backend/data`，含 SQLite 主库/WAL、OCR 原件、学生照片、Agent 审计、检查点/记忆与 Chroma 索引。环境变量中的私有目录和数据库路径应始终保留在此目录内。镜像使用 UID/GID `10001`；Docker 新命名卷继承镜像目录权限，已有卷或自行改成绑定目录时须确保此用户可写。不要将本机 Windows 数据路径原样填入 Linux 容器。

**启动新镜像会自动迁移已有数据。升级前先停止应用，并备份整个数据卷。** 停服后可使用下面的维护容器执行 SQLite 在线备份，同时保留整个卷的快照/归档（包括私有文件）；不要仅在有写入时复制 `.db` 主文件：

```sh
docker compose --env-file .env.production stop app
docker compose --env-file .env.production run --rm --no-deps app python -c "import sqlite3; from datetime import datetime, timezone; from pathlib import Path; p=Path('/app/chemai-backend/data/backups'); p.mkdir(exist_ok=True); src=sqlite3.connect('/app/chemai-backend/data/chemai.db'); dst=sqlite3.connect(str(p/('chemai-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.db'))); src.backup(dst); dst.close(); src.close()"
docker compose --env-file .env.production build
docker compose --env-file .env.production up -d
```

上面的备份命令适用于模板的默认数据库路径；若修改了 `DATABASE_URL`，同步调整维护命令。`run ... app python ...` 会覆盖默认启动 CMD，不会自动迁移数据库。卷内备份必须另行复制到外部备份存储，不能代替整卷备份。升级后可执行 `docker compose --env-file .env.production exec app python -m alembic current` 核对版本。

`docker compose down` 保留命名卷；**不要使用 `down -v`，它会删除卷。** 回滚应在停服后恢复迁移前的一致数据与匹配镜像，不通过盲目降级数据库代替备份恢复。

## 每周完整备份（Linux 服务器）

`deploy/backup.py` 使用宿主机 Python 3.10+ 和 Docker CLI，从当前 Compose app 容器识别命名数据卷。默认布局要求库文件为卷内 `chemai.db`。脚本短暂停止原本运行的容器，检查数据库，归档整个卷（含 WAL、OCR/照片等私有文件）、`.env.production`、Compose、Dockerfile、提交/镜像标识，以及存在时的 ChemAI Nginx 站点配置。普通异常或处理到的终止信号会尝试重启原容器；原本停止的容器保持停止。突然断电或强杀无法保证清理执行，需检查容器是否恢复。

应用恢复健康后，脚本校验 gzip 完整性，并在临时目录仅恢复数据库及 WAL 进行 `PRAGMA quick_check`，检查通过才将 `.partial` 改为正式归档。没有执行生产库覆盖恢复。锁避免两个备份脚本并发运行；部署升级、人工维护和恢复操作不要与备份同时进行。

安装前确认项目位于 `/opt/chemai-project`，磁盘空间足够，并在维护时段进行第一次运行；运行过程中网站会短暂不可用。以 root 执行：

```sh
cd /opt/chemai-project
python3 deploy/backup.py
```

出现 `Verified backup: /root/chemai-backups/current/chemai-auto-...tar.gz` 后，检查应用已恢复 healthy，再安装并先手动测试 systemd 服务：

```sh
install -m 644 deploy/chemai-backup.service /etc/systemd/system/chemai-backup.service
install -m 644 deploy/chemai-backup.timer /etc/systemd/system/chemai-backup.timer
systemd-analyze verify /etc/systemd/system/chemai-backup.service /etc/systemd/system/chemai-backup.timer
systemctl daemon-reload
systemctl start chemai-backup.service
systemctl status chemai-backup.service --no-pager
```

服务成功后启用每周日北京时间03:30的任务；`Persistent=true` 会补跑关机期间错过的任务，因此补跑时也可能短暂停服：

```sh
systemctl enable --now chemai-backup.timer
systemctl list-timers --all chemai-backup.timer --no-pager
```

归档含账号数据、照片和真实 API/JWT 配置，目录为0700、归档为0600，仅供管理员使用。默认不自动删除旧归档或旧部署手动备份；定期监测容量，将验证后的归档另外存至可信设备/异机存储，再按需要清理。**同一服务器上的备份不能抵御整机或磁盘丢失。** TLS私钥、Git部署私钥和系统其他站点未包含在内；源代码按归档的提交标识从私有Git仓库取得，TLS证书按既有Certbot配置重新签发。

恢复时先在隔离位置检查归档、选择匹配的代码/镜像版本，再停止应用、备份现状并恢复数据和配置，保持数据目录UID/GID 10001；不要向运行中的数据卷直接解压。若备份失败，先检查 `docker compose --env-file .env.production ps` 和 `journalctl -u chemai-backup.service -n 40 --no-pager`，必要时 `docker start chemai-project-app-1` 恢复运行。日志不应打印环境文件内容。

本地隔离检查（不访问业务库、不调用Docker）：

```powershell
python -W error::ResourceWarning -m unittest discover -s scripts/tests -p test_backup.py -v
```

## 验证范围

配置文件准备完成不等于已上线。实际镜像构建、Linux 运行、持久化重启与真实模型/OCR 仍需在有 Docker 的部署主机验收；不读取本机业务库或复制真实 `.env` 到镜像。已有系统测试入口见[系统回归与 CI](../chemai-backend/docs/system-testing.md)。
