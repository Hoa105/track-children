[CmdletBinding()]
param(
    [string]$ApiBaseUrl,
    [string]$VideoUploadBaseUrl,
    [switch]$Release,
    [switch]$VideoUploadTiming,
    [switch]$NoInstall,
    [switch]$RequireBackend,
    [string]$DeviceId = '',
    [ValidateRange(0, 65535)][int]$MediaPort = 0
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (-not $PSBoundParameters.ContainsKey('ApiBaseUrl')) {
    $ApiBaseUrl = if ($Release) { 'https://api.trackchildren.tech/api/v1' } else { 'http://127.0.0.1:8000/api/v1' }
}
$api = $null
if (-not [Uri]::TryCreate($ApiBaseUrl, [UriKind]::Absolute, [ref]$api) -or
    $api.Scheme -notin @('http', 'https') -or
    $api.AbsolutePath.TrimEnd('/') -ne '/api/v1' -or
    $api.Query -or $api.Fragment) {
    throw 'ApiBaseUrl must be an HTTP(S) URL ending in /api/v1 (without query or fragment).'
}
if ($Release -and -not $VideoUploadBaseUrl -and
    $api.GetLeftPart([UriPartial]::Authority) -eq 'https://api.trackchildren.tech') {
    $VideoUploadBaseUrl = 'https://api-direct.trackchildren.tech'
}
if ($VideoUploadBaseUrl) {
    $upload = $null
    if (-not [Uri]::TryCreate($VideoUploadBaseUrl, [UriKind]::Absolute, [ref]$upload) -or
        $upload.Scheme -ne 'https' -or -not $upload.Host -or $upload.AbsolutePath -ne '/' -or
        $upload.UserInfo -or $upload.Query -or $upload.Fragment) {
        throw 'VideoUploadBaseUrl must be an HTTPS origin without a path, query or fragment.'
    }
    $VideoUploadBaseUrl = $upload.GetLeftPart([UriPartial]::Authority)
}

function Get-ApkApplicationId([string]$Apk, [string]$AdbPath) {
    $aapt = (Get-Command aapt -ErrorAction SilentlyContinue).Source
    if (-not $aapt) {
        $sdkRoots = @((Split-Path -Parent (Split-Path -Parent $AdbPath)), $env:ANDROID_HOME, $env:ANDROID_SDK_ROOT)
        foreach ($sdk in ($sdkRoots | Where-Object { $_ } | Select-Object -Unique)) {
            $aapt = Get-ChildItem -LiteralPath (Join-Path $sdk 'build-tools') -Directory -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -match '^\d+\.\d+\.\d+(?:[-.].+)?$' } |
                Sort-Object { [version]($_.Name -replace '^(\d+\.\d+\.\d+).*$', '$1') } -Descending |
                ForEach-Object { Join-Path $_.FullName 'aapt.exe' } |
                Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
                Select-Object -First 1
            if ($aapt) { break }
        }
    }
    if (-not $aapt) { throw 'aapt was not found. Install Android SDK Build-Tools.' }

    $badging = & $aapt dump badging $Apk
    $package = $badging | Select-String "^package:\s+name='([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)'" | Select-Object -First 1
    if ($LASTEXITCODE -ne 0 -or -not $package) { throw "Could not read the Application ID from $Apk." }
    return $package.Matches[0].Groups[1].Value
}

if (-not $NoInstall) {
    $adb = (Get-Command adb -ErrorAction SilentlyContinue).Source
    if (-not $adb) { throw 'adb was not found. Add Android SDK Platform-Tools to PATH or use -NoInstall.' }
    $deviceOutput = & $adb devices
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Android devices.' }
    $devices = @($deviceOutput | Select-String '^([^\s]+)\s+device$' | ForEach-Object { $_.Matches[0].Groups[1].Value })
    if ($DeviceId) {
        if ($DeviceId -cnotin $devices) { throw "Android device $DeviceId is not ready. Check the USB debugging connection." }
    } elseif ($devices.Count -eq 1) {
        $DeviceId = $devices[0]
    } elseif ($devices.Count -eq 0) {
        throw 'Connect an Android device with USB debugging enabled or use -NoInstall.'
    } else {
        throw 'Multiple Android devices found. Pass -DeviceId <id>.'
    }
}

Push-Location (Join-Path $root 'mobile')
try {
    $mode = if ($Release) { 'release' } else { 'debug' }
    $timing = if ($VideoUploadTiming) { 'true' } else { 'false' }
    & flutter build apk "--$mode" --no-pub `
        "--dart-define=DEMO_MODE=false" `
        "--dart-define=API_BASE_URL=$ApiBaseUrl" `
        "--dart-define=VIDEO_UPLOAD_BASE_URL=$VideoUploadBaseUrl" `
        "--dart-define=VIDEO_UPLOAD_TIMING=$timing"
    if ($LASTEXITCODE -ne 0) { throw 'Flutter APK build failed.' }
    $apk = Join-Path (Get-Location) "build\app\outputs\flutter-apk\app-$mode.apk"
    Write-Host "APK: $apk"
    if ($NoInstall) { return }

    $applicationId = Get-ApkApplicationId -Apk $apk -AdbPath $adb
    $isLocalApi = $api.IsLoopback
    if ($isLocalApi -or $RequireBackend) {
        $healthUrl = $api.GetLeftPart([UriPartial]::Authority) + '/health'
        try {
            $health = Invoke-RestMethod $healthUrl -TimeoutSec 10 -ErrorAction Stop
            if ($health.status -ne 'ok') { throw 'Health response status is not ok.' }
            Write-Host "Backend ready: $healthUrl"
        } catch {
            $hint = if ($isLocalApi -and $api.Port -eq 18000) {
                'Start the local stack from the repository root with .\track.ps1 start.'
            } elseif ($isLocalApi) {
                "Start the backend from the backend directory: python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port $($api.Port)."
            } else {
                'Check ApiBaseUrl and that the backend is running and reachable.'
            }
            $message = "Backend unavailable at $healthUrl. $hint"
            if ($RequireBackend) { throw $message }
            Write-Warning "$message Continuing APK installation; server features will be unavailable until the backend is ready."
        }
    }
    if ($isLocalApi) {
        $forwardPorts = @($api.Port)
        if ($MediaPort -and $MediaPort -ne $api.Port) { $forwardPorts += $MediaPort }
        foreach ($port in $forwardPorts) {
            & $adb -s $DeviceId reverse "tcp:$port" "tcp:$port"
            if ($LASTEXITCODE -ne 0) {
                throw "Could not forward localhost:$port to device $DeviceId."
            }
            Write-Host "ADB reverse: device localhost:$port -> host localhost:$port"
        }
    }
    $installOutput = & $adb -s $DeviceId install -r --user 0 $apk
    $installExitCode = $LASTEXITCODE
    $installOutput | ForEach-Object { Write-Host $_ }
    if ($installExitCode -ne 0 -or -not ($installOutput -match '^Success\s*$')) {
        throw "Could not install $applicationId on Android device $DeviceId."
    }
    $installed = & $adb -s $DeviceId shell pm path --user 0 $applicationId
    if ($LASTEXITCODE -ne 0 -or -not ($installed -match '^package:')) {
        throw "Could not verify $applicationId for user 0 on Android device $DeviceId."
    }
    Write-Host "Installed $applicationId on Android device $DeviceId. Backend: $ApiBaseUrl"
    if ($Release) {
        $componentPattern = '^' + [regex]::Escape($applicationId) + '/[A-Za-z0-9_.$]+$'
        # Some devices take a moment to expose the launcher activity after installation.
        for ($attempt = 0; $attempt -lt 5; $attempt++) {
            $resolved = & $adb -s $DeviceId shell cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p $applicationId
            $component = @($resolved) -cmatch $componentPattern | Select-Object -First 1
            if ($component) { break }
            if ($attempt -lt 4) { Start-Sleep -Seconds 1 }
        }
        if (-not $component) { throw "$applicationId was installed, but Android did not report its launcher activity." }
        $launch = & $adb -s $DeviceId shell am start -W --user 0 -n $component
        if ($LASTEXITCODE -ne 0 -or -not ($launch -match '^Status:\s+ok\s*$')) {
            throw "$applicationId was installed, but Android did not confirm the app was opened."
        }
        Write-Host "Opened $applicationId"
    }
} finally {
    Pop-Location
}
