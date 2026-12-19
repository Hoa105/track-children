# Isolated script regression checks: no Flutter build, device access or HTTP.
$ErrorActionPreference = 'Stop'
$buildScript = Join-Path $PSScriptRoot 'build-mobile.ps1'
$global:buildMobileTestHealthMode = 'offline'
$global:buildMobileTestCommands = [System.Collections.Generic.List[string]]::new()
$global:buildMobileTestPackage = 'tech.trackchildren.app'
$global:buildMobileTestInstalledPackage = $global:buildMobileTestPackage
$global:buildMobileTestDevices = @('test-device')
$global:buildMobileTestLaunchStatus = 'Status: ok'

function flutter {
    $global:buildMobileTestCommands.Add("flutter $args")
    $global:LASTEXITCODE = 0
}
function Get-Command {
    param([string]$Name, $ErrorAction)
    switch ($Name) {
        'adb' { [pscustomobject]@{ Source = 'Invoke-TestAdb' } }
        'aapt' { [pscustomobject]@{ Source = 'Invoke-TestAapt' } }
        default { throw "Unexpected command lookup: $Name" }
    }
}
function Invoke-TestAapt {
    $global:buildMobileTestCommands.Add("aapt $args")
    $global:LASTEXITCODE = 0
    "package: name='$global:buildMobileTestPackage' versionCode='1'"
}
function Invoke-TestAdb {
    $global:buildMobileTestCommands.Add("adb $args")
    $global:LASTEXITCODE = 0
    if ("$args" -eq 'devices') {
        $global:buildMobileTestDevices | ForEach-Object { "$_ device" }
    } elseif ("$args" -match ' install -r --user 0 ') {
        'Success'
    } elseif ("$args" -match ' pm path --user 0 ' -and $args[-1] -eq $global:buildMobileTestInstalledPackage) {
        "package:/data/app/$global:buildMobileTestInstalledPackage/base.apk"
    } elseif ("$args" -match ' resolve-activity ' -and $args[-1] -eq $global:buildMobileTestInstalledPackage) {
        "$global:buildMobileTestInstalledPackage/com.example.track_children.StartActivity"
    } elseif ("$args" -match ' am start -W ') {
        $global:buildMobileTestLaunchStatus
    }
}
function Invoke-RestMethod {
    param($Uri, $TimeoutSec, $ErrorAction)
    $global:buildMobileTestCommands.Add("health $Uri")
    switch ($global:buildMobileTestHealthMode) {
        'offline' { throw 'Unable to connect to the remote server' }
        'unhealthy' { return @{ status = 'starting' } }
        'ready' { return @{ status = 'ok' } }
    }
}
function Assert-Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

foreach ($mode in @('offline', 'unhealthy', 'ready')) {
    $global:buildMobileTestCommands.Clear()
    $global:buildMobileTestHealthMode = $mode
    $warnings = @()
    & $buildScript -DeviceId test-device -WarningVariable warnings -WarningAction SilentlyContinue
    Assert-Check ([bool]($global:buildMobileTestCommands -match 'adb .* reverse tcp:8000 tcp:8000')) 'Missing USB forwarding'
    Assert-Check ([bool]($global:buildMobileTestCommands -match 'adb .* install -r')) "Installation blocked for $mode backend"
    Assert-Check (($warnings.Count -gt 0) -eq ($mode -ne 'ready')) 'Unexpected backend warning state'
}

$global:buildMobileTestCommands.Clear()
& $buildScript -DeviceId test-device -ApiBaseUrl 'http://127.0.0.1:18000/api/v1' -MediaPort 19000
Assert-Check ([bool]($global:buildMobileTestCommands -match 'adb .* reverse tcp:18000 tcp:18000')) 'Missing local API forwarding'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'adb .* reverse tcp:19000 tcp:19000')) 'Missing local media forwarding'

foreach ($url in @('http://127.0.0.1:8000/api/v1', 'https://api.example.test/api/v1')) {
    $global:buildMobileTestCommands.Clear()
    $global:buildMobileTestHealthMode = 'offline'
    $failed = $false
    try { & $buildScript -DeviceId test-device -ApiBaseUrl $url -RequireBackend }
    catch { $failed = $_.Exception.Message -match 'Backend unavailable' }
    Assert-Check $failed 'RequireBackend must report backend failure'
    Assert-Check (-not ($global:buildMobileTestCommands -match 'adb .* install -r')) 'Installed despite RequireBackend failure'
}

$global:buildMobileTestCommands.Clear()
& $buildScript -NoInstall
Assert-Check ($global:buildMobileTestCommands.Count -eq 1 -and $global:buildMobileTestCommands[0] -match '^flutter build apk --debug ') 'NoInstall accessed backend or device'
Assert-Check ($global:buildMobileTestCommands[0] -match 'VIDEO_UPLOAD_BASE_URL=\s') 'Debug build unexpectedly used a direct upload origin'

$global:buildMobileTestCommands.Clear()
& $buildScript -Release -NoInstall -ApiBaseUrl 'https://api.example.test/api/v1'
Assert-Check ($global:buildMobileTestCommands[0] -match 'VIDEO_UPLOAD_BASE_URL=\s') 'Custom API release inherited the production upload origin'

$global:buildMobileTestCommands.Clear()
& $buildScript -Release -NoInstall -VideoUploadBaseUrl 'https://upload.example.test/'
Assert-Check ($global:buildMobileTestCommands[0] -match 'VIDEO_UPLOAD_BASE_URL=https://upload\.example\.test\s') 'Explicit upload origin did not override the default'

$global:buildMobileTestCommands.Clear()
$failed = $false
try { & $buildScript -ApiBaseUrl 'invalid-url' -NoInstall }
catch { $failed = $_.Exception.Message -match 'ApiBaseUrl must' }
Assert-Check $failed 'Invalid URL was accepted'
Assert-Check ($global:buildMobileTestCommands.Count -eq 0) 'Invalid URL triggered a build'

$global:buildMobileTestCommands.Clear()
& $buildScript -Release
Assert-Check ([bool]($global:buildMobileTestCommands -match 'flutter .*--release .*API_BASE_URL=https://api\.trackchildren\.tech/api/v1\s')) 'Release did not default to the live backend'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'flutter .*--release .*VIDEO_UPLOAD_BASE_URL=https://api-direct\.trackchildren\.tech\s')) 'Production release did not default to direct video upload'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'aapt .*app-release\.apk$')) 'Release did not inspect the built APK'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'adb -s test-device install -r --user 0 .*app-release\.apk$')) 'Release did not install on the only connected device'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'pm path --user 0 tech\.trackchildren\.app$')) 'Release did not verify its application ID'
Assert-Check ([bool]($global:buildMobileTestCommands -match 'am start -W --user 0 -n tech\.trackchildren\.app/')) 'Release did not open the verified app'
Assert-Check (-not ($global:buildMobileTestCommands -match 'reverse|pm path --user 0 com\.example\.track_children$')) 'Release used local forwarding or the old application ID'

$global:buildMobileTestCommands.Clear()
$global:buildMobileTestInstalledPackage = 'com.example.track_children'
$failed = $false
try { & $buildScript -Release }
catch { $failed = $_.Exception.Message -match 'Could not verify tech\.trackchildren\.app' }
Assert-Check $failed 'Verification accepted the old app'
Assert-Check (-not ($global:buildMobileTestCommands -match 'am start')) 'Opened an unverified app'

$global:buildMobileTestCommands.Clear()
$global:buildMobileTestInstalledPackage = $global:buildMobileTestPackage
$global:buildMobileTestLaunchStatus = 'Error: Activity not started'
$failed = $false
try { & $buildScript -Release }
catch { $failed = $_.Exception.Message -match 'Android did not confirm the app was opened' }
Assert-Check $failed 'Launch failure was reported as success when ADB exited with code 0'

$global:buildMobileTestCommands.Clear()
$global:buildMobileTestDevices = @('test-device', 'second-device')
$failed = $false
try { & $buildScript -Release }
catch { $failed = $_.Exception.Message -match 'Multiple Android devices' }
Assert-Check $failed 'Multiple devices were accepted without a device ID'
Assert-Check (-not ($global:buildMobileTestCommands -match '^flutter')) 'Started a build before selecting a device'
Write-Host 'All build-mobile regression checks passed.'
