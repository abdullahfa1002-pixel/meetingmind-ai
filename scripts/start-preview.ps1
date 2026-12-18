# Starts an isolated, password-protected test workspace. Cloudflare handles its HTTPS traffic.
param(
    [Parameter(Mandatory=$true)][string]$Cloudflared,
    [string]$Python = '.meetingmind-venv/Scripts/python.exe',
    [ValidateRange(1024,65535)][int]$Port = 8787,
    [string]$LocalModelUrl,
    [string]$LocalModelName,
    [string]$LocalModelKeyFile
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$cloudflaredPath = (Resolve-Path -LiteralPath $Cloudflared).Path
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$preview = Join-Path $root '.tooling/preview-deployment'
$frontend = Join-Path $root 'frontend/dist'
if (-not (Test-Path -LiteralPath (Join-Path $frontend 'index.html'))) {
    throw 'Build the same-origin frontend with npm --prefix frontend run build first.'
}
$probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
$probe.Server.ExclusiveAddressUse = $true
try { $probe.Start() } finally { $probe.Stop() }
New-Item -ItemType Directory -Path $preview -Force | Out-Null
$secretFile = Join-Path $preview 'workspace.key'
if (-not (Test-Path -LiteralPath $secretFile)) {
    $password = & $pythonPath -c "import secrets; print(secrets.token_urlsafe(32))"
    if ($LASTEXITCODE -ne 0 -or $password.Length -lt 32) { throw 'Could not generate an access password.' }
    Set-Content -LiteralPath $secretFile -Value $password -Encoding ASCII
}
. (Join-Path $PSScriptRoot 'local-tools.ps1')
$tunnel = $null
$api = $null
try {
    $tunnelLog = Join-Path $preview 'tunnel.log'
    $tunnelConfig = @{
        FilePath = $cloudflaredPath
        ArgumentList = @('tunnel','--no-autoupdate','--protocol','http2','--edge-ip-version','4',
                         '--url',"http://127.0.0.1:$Port")
        PassThru = $true
        WindowStyle = 'Hidden'
        RedirectStandardError = $tunnelLog
        RedirectStandardOutput = Join-Path $preview 'tunnel.out.log'
    }
    $tunnel = Start-Process @tunnelConfig
    $public = $null
    for ($i = 0; $i -lt 160 -and -not $tunnel.HasExited -and -not $public; $i++) {
        $match = Select-String -LiteralPath $tunnelLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($match) { $public = $match.Matches[0].Value } else { Start-Sleep -Milliseconds 300 }
    }
    if (-not $public) { throw "The free tunnel did not establish. Check $tunnelLog." }

    foreach ($name in @('OPENAI_API_KEY','GROQ_API_KEY','GEMINI_API_KEY','HF_TOKEN','MM_OLLAMA_URL',
                        'MM_LOCAL_LLM_URL','MM_LOCAL_LLM_MODEL','MM_LOCAL_LLM_API_KEY','MM_FRONTEND_ORIGIN','MM_ALLOWED_HOSTS')) {
        Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
    }
    $env:MM_APP_ENV = 'production'
    $env:MM_PUBLIC_ORIGIN = $public
    $env:MM_STORAGE = Join-Path $preview 'storage'
    $env:MM_MODEL_DIR = Join-Path $root 'storage/models'
    $env:MM_FRONTEND_DIR = $frontend
    $env:MM_WORKSPACE_PASSWORD = (Get-Content -Raw -LiteralPath $secretFile).Trim()
    $env:MM_GENERATION_PRIVATE_DEBUG = '0'
    $env:MM_CLOUD_PROVIDERS = '0'
    $env:PYTHON_DOTENV_DISABLED = '1'
    if ($LocalModelUrl) {
        $env:MM_LOCAL_LLM_URL = $LocalModelUrl
        $env:MM_LOCAL_LLM_MODEL = $LocalModelName
        if ($LocalModelKeyFile) { $env:MM_LOCAL_LLM_API_KEY = (Get-Content -Raw -LiteralPath $LocalModelKeyFile).Trim() }
    }
    $apiConfig = @{
        FilePath = $pythonPath
        ArgumentList = @('-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',"$Port",'--workers','1')
        WorkingDirectory = $root
        PassThru = $true
        WindowStyle = 'Hidden'
        RedirectStandardOutput = Join-Path $preview 'api.out.log'
        RedirectStandardError = Join-Path $preview 'api.err.log'
    }
    $api = Start-Process @apiConfig
    $ready = $false
    for ($i = 0; $i -lt 100 -and -not $api.HasExited -and -not $ready; $i++) {
        try {
            $health = curl.exe -fs --max-time 2 -H "Host: $(([Uri]$public).Host)" "http://127.0.0.1:$Port/api/v1/health"
            $ready = ($LASTEXITCODE -eq 0) -and (($health | ConvertFrom-Json).status -eq 'ok')
            if (-not $ready) { Start-Sleep -Milliseconds 250 }
        } catch { Start-Sleep -Milliseconds 250 }
    }
    if (-not $ready) { throw "The preview API did not start. Check $preview/api.err.log." }
    Write-Host "MeetingMind test preview $public"
    Write-Host "Sign in at $public/access as meetingmind. Password file $secretFile"
    Write-Host 'Use public test recordings. Keep this terminal open.'
    while (-not $api.HasExited -and -not $tunnel.HasExited) { Start-Sleep -Seconds 2 }
} finally {
    foreach ($process in @($api, $tunnel)) {
        if ($process -and -not $process.HasExited) { Stop-Process -InputObject $process -ErrorAction SilentlyContinue }
    }
}
