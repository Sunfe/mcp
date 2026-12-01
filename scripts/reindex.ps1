#requires -Version 5.1
param([ValidateSet('reindex', 'rag')][string]$Mode = 'reindex')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python is missing: $python"
}
Set-Location -LiteralPath $projectRoot
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$previousRagEnabled = $env:RAG_ENABLED
try {
    $env:RAG_ENABLED = if ($Mode -eq 'rag') { '1' } else { '0' }
    & $python -u -m app.rag.bootstrap
    $indexExitCode = $LASTEXITCODE
} finally {
    $env:RAG_ENABLED = $previousRagEnabled
}
exit $indexExitCode
