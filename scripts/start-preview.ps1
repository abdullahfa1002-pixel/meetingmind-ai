# Starts an isolated, password-protected workspace through a test-only HTTPS tunnel.
param(
    [string]$Cloudflared,
    [string]$SshKnownHosts,
    [string]$Python = '.meetingmind-venv/Scripts/python.exe',
    [ValidateRange(1024,65535)][int]$Port = 8787,
    [string]$FrontendOrigin,
    [string]$VercelCli,
    [string]$LocalModelUrl,
    [string]$LocalModelName,
    [string]$LocalModelKeyFile
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if ([bool]$Cloudflared -eq [bool]$SshKnownHosts) {
    throw 'Choose one tunnel using -Cloudflared or -SshKnownHosts.'
}
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
if ($VercelCli) {
    if (-not $FrontendOrigin) { throw 'Set -FrontendOrigin when syncing Vercel routes.' }
    $VercelCli = (Resolve-Path -LiteralPath $VercelCli).Path
}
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

function Get-PreviewOrigin {
    $match = Select-String -LiteralPath @($tunnelLog, $tunnelOutput) -Pattern $urlPattern -ErrorAction SilentlyContinue |
        Select-Object -Last 1
    if ($match) { $match.Matches[0].Value }
}

function Start-PreviewApi([string]$origin) {
    $env:MM_PUBLIC_ORIGIN = $origin
    $process = Start-Process @apiConfig
    for ($i = 0; $i -lt 100 -and -not $process.HasExited; $i++) {
        $health = curl.exe -fs --max-time 2 -H "Host: $(([Uri]$origin).Host)" "http://127.0.0.1:$Port/api/v1/health"
        if ($LASTEXITCODE -eq 0 -and ($health | ConvertFrom-Json).status -eq 'ok') { return $process }
        Start-Sleep -Milliseconds 250
    }
    if (-not $process.HasExited) { Stop-Process -InputObject $process }
    throw "The preview API did not start. Check $preview/api.err.log."
}

function Sync-PreviewRoutes([string]$origin) {
    & (Join-Path $PSScriptRoot 'publish-backend-routes.ps1') -BackendOrigin $origin -VercelCli $VercelCli
}

$tunnel = $null
$api = $null
try {
    $tunnelLog = Join-Path $preview 'tunnel.log'
    $tunnelOutput = Join-Path $preview 'tunnel.out.log'
    $tunnelConfig = @{
        PassThru = $true
        WindowStyle = 'Hidden'
        RedirectStandardError = $tunnelLog
        RedirectStandardOutput = $tunnelOutput
    }
    if ($SshKnownHosts) {
        $knownHosts = (Resolve-Path -LiteralPath $SshKnownHosts).Path
        $fingerprint = ssh-keygen.exe -lf $knownHosts
        $expected = 'SHA256:pG6qrBxubYfWa1Zadu/V0NUgjEDiBds/7e2xzte/QNM'
        if ($LASTEXITCODE -ne 0 -or @($fingerprint).Count -ne 1 -or $fingerprint -notmatch [regex]::Escape($expected)) {
            throw 'The known-hosts file must contain the verified localhost.run ED25519 key.'
        }
        $tunnelConfig.FilePath = (Get-Command ssh.exe).Source
        $tunnelConfig.ArgumentList = @('-T','-F','NUL','-o','BatchMode=yes','-o','ExitOnForwardFailure=yes',
            '-o','StrictHostKeyChecking=yes','-o','GlobalKnownHostsFile=NUL','-o',('"UserKnownHostsFile={0}"' -f $knownHosts),
            '-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','IdentityFile=none','-o','ServerAliveInterval=30',
            '-R',"80:127.0.0.1:$Port",'nokey@localhost.run')
        $urlPattern = 'https://[a-z0-9-]+(?:\.app)?\.lhr\.life'
    } else {
        $tunnelConfig.FilePath = (Resolve-Path -LiteralPath $Cloudflared).Path
        $tunnelConfig.ArgumentList = @('tunnel','--no-autoupdate','--protocol','http2','--edge-ip-version','4',
            '--url',"http://127.0.0.1:$Port")
        $urlPattern = 'https://[a-z0-9-]+\.trycloudflare\.com'
    }
    $tunnel = Start-Process @tunnelConfig
    $public = $null
    for ($i = 0; $i -lt 160 -and -not $tunnel.HasExited -and -not $public; $i++) {
        $public = Get-PreviewOrigin
        if (-not $public) { Start-Sleep -Milliseconds 300 }
    }
    if (-not $public) { throw "The free tunnel did not establish. Check $tunnelLog." }

    foreach ($name in @('OPENAI_API_KEY','GROQ_API_KEY','GEMINI_API_KEY','HF_TOKEN','MM_OLLAMA_URL',
                        'MM_LOCAL_LLM_URL','MM_LOCAL_LLM_MODEL','MM_LOCAL_LLM_API_KEY','MM_FRONTEND_ORIGIN','MM_ALLOWED_HOSTS')) {
        Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
    }
    $env:MM_APP_ENV = 'production'
    if ($FrontendOrigin) {
        $env:MM_FRONTEND_ORIGIN = $FrontendOrigin
    }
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
    $api = Start-PreviewApi $public
    $published = $null
    $signinOrigin = if ($FrontendOrigin) { $FrontendOrigin } else { $public }
    Write-Host "MeetingMind test preview $public"
    Write-Host "Sign in at $signinOrigin/access as meetingmind. Password file $secretFile"
    Write-Host 'Use public test recordings. Keep this terminal open.'
    while (-not $api.HasExited -and -not $tunnel.HasExited) {
        if ($VercelCli) {
            $current = Get-PreviewOrigin
            if ($current -and $current -ne $public) {
                Stop-Process -InputObject $api
                $api.WaitForExit()
                $api = Start-PreviewApi $current
                $public = $current
            }
            if ($public -ne $published) {
                try {
                    Sync-PreviewRoutes $public
                    $published = $public
                } catch {
                    Write-Warning $_.Exception.Message
                    Start-Sleep -Seconds 12
                }
            }
        }
        Start-Sleep -Seconds 2
    }
} finally {
    foreach ($process in @($api, $tunnel)) {
        if ($process -and -not $process.HasExited) { Stop-Process -InputObject $process -ErrorAction SilentlyContinue }
    }
}
