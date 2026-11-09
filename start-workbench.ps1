param([int]$Port = 8001)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
. (Join-Path $projectRoot '.tools\env.ps1')
. (Join-Path $projectRoot 'scripts\Import-LocalConfig.ps1')
Import-ChemAILocalConfig -Path (Join-Path $projectRoot 'chemai-backend\.env')
Push-Location $projectRoot
try {
    if (-not (Test-Path 'chemai-frontend\node_modules')) {
        npm --prefix chemai-frontend ci --offline=false --cache .tools/npm-cache
        if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败' }
    }
    npm --prefix chemai-frontend run build
    if ($LASTEXITCODE -ne 0) { throw '前端构建失败' }
    if (-not $env:JWT_SECRET_KEY) {
        $env:JWT_SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
        Write-Host '已为本次进程生成 JWT 密钥；重启后需要重新登录。'
    }
    Set-Location (Join-Path $projectRoot 'chemai-backend')
    python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw '数据库迁移失败' }
    Write-Host "出题工作台：http://127.0.0.1:$Port/workbench"
    Write-Host "学生学习空间：http://127.0.0.1:$Port/student/login"
    Write-Host "已有家长绑定入口：http://127.0.0.1:$Port/family/connect"
    Write-Host "题库管理：http://127.0.0.1:$Port/exam-banks"
    Write-Host "障碍诊断：http://127.0.0.1:$Port/diagnosis"
    Write-Host "自适应练习：http://127.0.0.1:$Port/practice"
    Write-Host "教师练习管理：http://127.0.0.1:$Port/practice/manage"
    Write-Host "答题卡OCR批改：http://127.0.0.1:$Port/ocr-grading"
    python -m uvicorn main:app --host 127.0.0.1 --port $Port
} finally { Pop-Location }
