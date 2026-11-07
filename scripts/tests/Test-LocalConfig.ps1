$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\Import-LocalConfig.ps1')
$fixturePath = [IO.Path]::GetTempFileName()
$configNames = @('LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL')
$originalValues = @{}
foreach ($name in $configNames) {
    $originalValues[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $null, 'Process')
}
function Assert-Config($Condition, $Message) {
    if (-not $Condition) { throw $Message }
}
function Write-Fixture([string]$Content) {
    [IO.File]::WriteAllText($fixturePath, $Content, [Text.UTF8Encoding]::new($true))
}
try {
    Import-ChemAILocalConfig -Path ($fixturePath + '.missing')
    Assert-Config (-not $env:LLM_API_KEY) 'Missing file must leave environment unchanged'

    Write-Fixture "# Example`n`nLLM_API_KEY='test-only-key'`nLLM_BASE_URL=https://example.invalid/v1`nLLM_MODEL=`"test-model`""
    Import-ChemAILocalConfig -Path $fixturePath
    Assert-Config ($env:LLM_API_KEY -eq 'test-only-key' -and $env:LLM_MODEL -eq 'test-model' -and $env:LLM_BASE_URL -eq 'https://example.invalid/v1') 'Quoted/BOM settings did not load'

    Write-Fixture 'LLM_API_KEY=other-test-only-key'
    Import-ChemAILocalConfig -Path $fixturePath
    Assert-Config ($env:LLM_API_KEY -eq 'test-only-key') 'Explicit environment must take precedence'

    [Environment]::SetEnvironmentVariable('LLM_API_KEY', $null, 'Process')
    Write-Fixture 'LLM_API_KEY='
    Import-ChemAILocalConfig -Path $fixturePath
    Assert-Config (-not $env:LLM_API_KEY) 'Empty setting must be skipped'

    $literalValue = '$(throw "do not execute")'
    Write-Fixture ('LLM_API_KEY=' + $literalValue)
    Import-ChemAILocalConfig -Path $fixturePath
    Assert-Config ($env:LLM_API_KEY -eq $literalValue) 'Values must remain literal'

    [Environment]::SetEnvironmentVariable('LLM_API_KEY', $null, 'Process')
    foreach ($badLine in @('NOT_ALLOWED=invalid', 'LLM_MODEL="unterminated', 'LLM_API_KEY=duplicate')) {
        Write-Fixture ("LLM_API_KEY=test-only-sensitive-value`n" + $badLine)
        $message = ''
        try { Import-ChemAILocalConfig -Path $fixturePath } catch { $message = $_.Exception.Message }
        Assert-Config ($message -and -not $message.Contains('test-only-sensitive-value')) 'Invalid file must fail without disclosing values'
        Assert-Config (-not $env:LLM_API_KEY) 'Invalid file must not partly change the environment'
    }
    Write-Output '8 local configuration checks passed (synthetic values only).'
} finally {
    foreach ($name in $configNames) {
        [Environment]::SetEnvironmentVariable($name, $originalValues[$name], 'Process')
    }
    if (Test-Path -LiteralPath $fixturePath) { [IO.File]::Delete($fixturePath) }
}
