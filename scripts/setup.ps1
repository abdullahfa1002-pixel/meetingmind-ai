param([switch]$SkipSpacyModel)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'local-tools.ps1')
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    function Invoke-Checked {
        param([string]$Program, [string[]]$Arguments)
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Program exited with code $LASTEXITCODE" }
    }
    Get-Command npm.cmd, ffmpeg, ffprobe -ErrorAction Stop | Out-Null
    $meetingPython = '.meetingmind-venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $meetingPython)) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            Invoke-Checked 'py' @('-3.11', '-m', 'venv', '.meetingmind-venv')
        } else {
            Invoke-Checked 'python3.11' @('-m', 'venv', '.meetingmind-venv')
        }
    }
    Invoke-Checked $meetingPython @('-m', 'ensurepip', '--upgrade')
    Invoke-Checked $meetingPython @('-m', 'pip', 'install', '-r', 'backend/requirements-ai.txt')
    if (-not $SkipSpacyModel) {
        Invoke-Checked $meetingPython @('-m', 'pip', 'install', 'https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl')
    }
    if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
    Invoke-Checked $meetingPython @('-m', 'scripts.init_db')
    Push-Location frontend
    try { Invoke-Checked 'npm.cmd' @('ci') } finally { Pop-Location }
} finally {
    Pop-Location
}
