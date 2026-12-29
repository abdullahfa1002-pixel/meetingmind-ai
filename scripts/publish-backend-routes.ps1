param(
    [Parameter(Mandatory)][Uri]$BackendOrigin,
    [Parameter(Mandatory)][string]$VercelCli
)

$ErrorActionPreference = 'Stop'
if (-not $BackendOrigin.IsAbsoluteUri -or $BackendOrigin.Scheme -ne 'https' -or
    $BackendOrigin.AbsolutePath -ne '/' -or $BackendOrigin.Query -or
    $BackendOrigin.Fragment -or $BackendOrigin.UserInfo) {
    throw 'Provide the backend HTTPS origin without a path or credentials.'
}
$origin = $BackendOrigin.GetLeftPart([UriPartial]::Authority)
$cli = (Resolve-Path -LiteralPath $VercelCli).Path
$frontend = Join-Path (Split-Path $PSScriptRoot -Parent) 'frontend'

$health = curl.exe -fsS --retry 2 --connect-timeout 6 --max-time 12 "$origin/api/v1/ready"
if ($LASTEXITCODE -ne 0 -or ($health | ConvertFrom-Json).status -ne 'ok') {
    throw 'The backend readiness probe did not pass over public HTTPS.'
}
foreach ($path in @('/access', '/api/v1/dashboard')) {
    $status = curl.exe -sS --connect-timeout 6 --max-time 12 -o NUL -w '%{http_code}' "$origin$path"
    if ($LASTEXITCODE -ne 0 -or $status -ne '401') {
        throw "The backend did not protect $path with HTTP 401. Vercel routes were not changed."
    }
}

$diff = & $cli routes list --diff --json --cwd $frontend | ConvertFrom-Json
if ($diff.reason -ne 'not_found' -or $diff.message -notlike 'No staged changes to diff.*') {
    throw 'Could not confirm a clean Vercel route staging area. Review existing staged changes before publishing.'
}

& $cli routes update 'MeetingMind API proxy' --cwd $frontend --dest ($origin + '/api/v1/$1') --yes
if ($LASTEXITCODE -ne 0) { throw 'Could not stage the Vercel API route.' }
& $cli routes update 'MeetingMind workspace sign-in' --cwd $frontend --dest "$origin/access" --yes
if ($LASTEXITCODE -ne 0) { throw 'Could not stage the Vercel sign-in route. Review the staged API change before retrying.' }
& $cli routes publish --cwd $frontend --yes
if ($LASTEXITCODE -ne 0) { throw 'Could not publish the Vercel routes. Review the staged changes before retrying.' }
