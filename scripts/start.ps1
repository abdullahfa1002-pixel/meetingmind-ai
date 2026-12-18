$ErrorActionPreference = 'Stop'

function Test-LocalPort {
    param([int]$Port)
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Server.ExclusiveAddressUse = $true
        $listener.Start()
        return $false
    } catch [System.Net.Sockets.SocketException] {
        return $true
    } finally {
        $listener.Stop()
    }
}

function Test-MeetingMindFrontend {
    try {
        $page = Invoke-WebRequest 'http://127.0.0.1:5173/' -UseBasicParsing -TimeoutSec 2
        return $page.Content -match '<title>MeetingMind AI</title>'
    } catch {
        return $false
    }
}

function Test-MeetingMindBackend {
    try {
        $schema = Invoke-RestMethod 'http://127.0.0.1:8000/openapi.json' -TimeoutSec 2
        $health = Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/health' -TimeoutSec 2
        return $schema.info.title -eq 'MeetingMind AI' -and $health.status -eq 'ok'
    } catch {
        return $false
    }
}

$frontendRunning = Test-LocalPort 5173
$backendRunning = Test-LocalPort 8000
if ($frontendRunning -and -not (Test-MeetingMindFrontend)) {
    throw 'Port 5173 is in use by another service. Free that port before starting MeetingMind AI.'
}
if ($backendRunning -and -not (Test-MeetingMindBackend)) {
    throw 'Port 8000 is in use by another service. Free that port before starting MeetingMind AI.'
}
if ($frontendRunning -and $backendRunning) {
    Write-Host 'MeetingMind AI is already running at http://127.0.0.1:5173'
    return
}

. (Join-Path $PSScriptRoot 'local-tools.ps1')
$meetingRoot = Split-Path $PSScriptRoot -Parent
$meetingPython = Join-Path $meetingRoot '.meetingmind-venv/Scripts/python.exe'
if (-not $frontendRunning) {
    $meetingNpm = (Get-Command npm.cmd).Source
}
$meetingLogs = Join-Path $meetingRoot 'storage/logs'
$backend = $null
try {
    if (-not $backendRunning) {
        New-Item -ItemType Directory -Path $meetingLogs -Force | Out-Null
        $backend = Start-Process -FilePath $meetingPython -ArgumentList '-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port','8000' `
            -WorkingDirectory $meetingRoot -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $meetingLogs 'backend.out.log') `
            -RedirectStandardError (Join-Path $meetingLogs 'backend.err.log')
        $meetingReady = $false
        for ($attempt = 0; $attempt -lt 20 -and -not $backend.HasExited; $attempt++) {
            if (Test-MeetingMindBackend) {
                $meetingReady = $true
                break
            }
            Start-Sleep -Milliseconds 250
        }
        if (-not $meetingReady -or $backend.HasExited) {
            throw "Backend startup failed. See $meetingLogs/backend.err.log"
        }
    }
    if ($frontendRunning) {
        Write-Host 'Reconnected MeetingMind AI at http://127.0.0.1:5173. Keep this terminal open.'
        Wait-Process -InputObject $backend
        return
    }
    Push-Location (Join-Path $meetingRoot 'frontend')
    try {
        Write-Host 'MeetingMind AI http://127.0.0.1:5173 | API docs http://127.0.0.1:8000/docs'
        & $meetingNpm run dev
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally {
        Pop-Location
    }
} finally {
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id }
}
