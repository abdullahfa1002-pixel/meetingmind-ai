$meetingTools = Join-Path (Split-Path $PSScriptRoot -Parent) '.tooling'
foreach ($meetingNode in (Get-ChildItem -LiteralPath $meetingTools -Directory -Filter 'node-v*-win-*' -ErrorAction SilentlyContinue)) {
    if (Test-Path -LiteralPath (Join-Path $meetingNode.FullName 'npm.cmd')) {
        $env:Path = $meetingNode.FullName + [IO.Path]::PathSeparator + $env:Path
        break
    }
}
foreach ($meetingMedia in (Get-ChildItem -LiteralPath $meetingTools -Directory -Filter 'ffmpeg-*' -ErrorAction SilentlyContinue)) {
    $meetingMediaBin = Join-Path $meetingMedia.FullName 'bin'
    if (Test-Path -LiteralPath (Join-Path $meetingMediaBin 'ffprobe.exe')) {
        $env:Path = $meetingMediaBin + [IO.Path]::PathSeparator + $env:Path
        break
    }
}
