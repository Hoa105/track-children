[CmdletBinding()]
param([string]$DeviceId, [switch]$History)

$ErrorActionPreference = 'Stop'
$adb = (Get-Command adb -ErrorAction Stop).Source
$deviceArgs = @()
if ($DeviceId) { $deviceArgs = @('-s', $DeviceId) }
$appPid = ((& $adb @deviceArgs shell pidof tech.trackchildren.app) -join '').Trim()
if ($LASTEXITCODE -ne 0 -or $appPid -notmatch '^\d+$') {
    throw 'Open the Track Children Android app before starting the measurement.'
}

[string[]]$modeArgs = if ($History) { '-d' } else { '-T', '1' }
if (-not $History) {
    Write-Host 'Choose a video from the library and tap Send to AI once. Press Ctrl+C when send_finished appears.'
}
& $adb @deviceArgs logcat @modeArgs "--pid=$appPid" -v raw 'flutter:I' '*:S' | ForEach-Object {
    if ($_ -match '^\[VIDEO_UPLOAD_TIMING\] (stage=[a-z_]+ ms=\d+(?: (?:attempt|bytes|status)=\d+)*)$') {
        $Matches[1]
    }
}
if ($LASTEXITCODE -ne 0) { throw 'ADB could not read Android logs.' }
