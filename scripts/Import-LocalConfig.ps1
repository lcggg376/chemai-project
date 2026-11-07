function Import-ChemAILocalConfig {
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return }
    $allowedNames = @(
        'LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL',
        'JWT_SECRET_KEY', 'ACCESS_TOKEN_EXPIRE_MINUTES', 'DATABASE_URL'
    )
    $values = @{}
    $lineNumber = 0
    foreach ($line in [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)) {
        $lineNumber++
        $entry = $line.Trim()
        if (-not $entry -or $entry.StartsWith('#')) { continue }
        if ($entry -cnotmatch '^([A-Z][A-Z0-9_]*)\s*=(.*)$') {
            throw "本地配置第 $lineNumber 行格式无效，请使用 NAME=value；不会执行配置内容。"
        }
        $name, $value = $Matches[1], $Matches[2].Trim()
        if ($name -cnotin $allowedNames -or $values.ContainsKey($name)) {
            throw "本地配置第 $lineNumber 行包含不支持或重复的配置项。"
        }
        if ($value.StartsWith('"') -or $value.StartsWith("'")) {
            if ($value.Length -lt 2 -or $value[-1] -ne $value[0]) {
                throw "本地配置第 $lineNumber 行引号未闭合。"
            }
            $value = $value.Substring(1, $value.Length - 2)
        }
        $values[$name] = $value
    }
    # Validate the entire file before changing the environment. Values are literal
    # strings, never PowerShell expressions. Existing environment settings win.
    foreach ($name in $values.Keys) {
        if ($values[$name] -and -not [Environment]::GetEnvironmentVariable($name, 'Process')) {
            [Environment]::SetEnvironmentVariable($name, $values[$name], 'Process')
        }
    }
}
