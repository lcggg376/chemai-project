# 系统回归与 CI

当前常驻检查是现有功能的确定性回归，不等同于 31 号文档的完整七层 AI 评测。人工 Golden 标准答案、独立判官校准、真实供应商质量与逐页人工验收仍未完成；不采用不存在的 100 条数据或旧版三层百分比冒充验收。

## 本地运行

从项目根目录打开 PowerShell，先加载便携环境。正常业务库不用于测试；pytest fixture 使用临时库。安装开发依赖会固定测试用 AnyIO 4.14.1：当前 FastAPI 所允许的旧版 Starlette TestClient 使用了 AnyIO 4.15 起弃用的别名；升级框架时应重新核验并移除此兼容固定。不要用忽略警告来替代兼容验证。

```powershell
. .\.tools\env.ps1
python -m pip install -r chemai-backend/requirements-dev.txt
python -m pip check
npm --prefix chemai-frontend ci
npm --prefix chemai-frontend test
npm --prefix chemai-frontend run build
New-Item -ItemType Directory -Force qa-artifacts/ci | Out-Null
$env:DATABASE_URL = 'sqlite:///' + ((Join-Path $env:TEMP 'chemai-test-unused.db').Replace('\', '/'))
$env:PRACTICE_REAL_VERIFY = '0'
Push-Location chemai-backend
python -m pytest -q -W error::DeprecationWarning --tb=short --junitxml=../qa-artifacts/ci/pytest.xml
Pop-Location
python scripts/check_regression.py qa-artifacts/ci/pytest.xml --output qa-artifacts/ci/gate.json
./scripts/tests/Test-LocalConfig.ps1
```

任何一条命令非零退出都表示本轮未通过，不应只检查最后一条命令。真实 AI/OCR 是另行显式配置、使用合成数据的验收，默认跳过的真实练习测试不能算通过。

## 基线与认证覆盖

`scripts/baselines/pytest.json` 保存逐测试 ID 的已审核状态。`scripts/check_regression.py` 拒绝失败/错误、基线测试消失、原通过项或新增项被跳过、缺失/空/损坏报告；原先显式允许跳过的真实供应商测试可继续跳过，变成通过会单列。新增通过项也单列。CI 不会自动改写基线；接受新增覆盖或删除旧测试必须审查差异并在全量成功后显式更新，不能把失败或新的跳过写入基线以放行。

`tests/test_api_auth_coverage.py` 动态枚举所有 `/api/` 方法，包括隐藏兼容路由，无凭证及无效 Bearer 都必须返回 401。业务公开白名单固定为登录和家长邀请码注册；新增公开 API 必须显式审查。该检查补充现有角色/对象授权测试，不替代合法请求的功能断言。前端 HTML 和 API 文档的公开策略保持既有契约。

## CI 状态与边界

`.github/workflows/system-regression.yml` 在 PR、master/main 推送或手动触发时运行 Windows/Python 3.12/Node 24 环境：安装与依赖一致性、前端测试/构建、后端全量（弃用警告视为错误）、逐 ID 基线、本地配置检查，并始终归档 JUnit/门禁结果。CI 不需要真实模型密钥，不访问业务库，也不运行生产迁移。

配置文件已提供，只有提交并推送到 GitHub 后才会实际执行。要在平台层阻止绕过合并，仓库管理员还需在分支保护/ruleset 中将该工作流的 `regression` 检查设为 required；新增 YAML 本身不会开启分支保护。本轮不自动推送或更改仓库设置。

上游兼容问题：[Starlette #3497](https://github.com/Kludex/starlette/issues/3497)。
