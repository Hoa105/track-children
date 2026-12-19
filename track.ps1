[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('help', 'setup', 'start', 'stop', 'status', 'logs', 'deploy', 'migrate', 'apk')]
    [string]$Action = 'help',
    [Parameter(Position = 1)][string]$Service,
    [switch]$Live,
    [switch]$SharedAiDatabase,
    [switch]$LegacyAiDatabase,
    [switch]$Release,
    [switch]$VideoUploadTiming,
    [switch]$NoInstall,
    [switch]$Follow,
    [switch]$ApproveAuthCompaction,
    [ValidateSet('all', 'backend', 'ai')][string]$Target = 'all',
    [string]$DeviceId,
    [string]$ApiBaseUrl,
    [string]$VideoUploadBaseUrl
)

$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
$profileName = if ($Live) { 'live' } else { 'local' }
$project = if ($Live) { 'track-children' } else { 'track-children-local' }
$configFile = Join-Path $repo ".env.$profileName"
$baseCompose = Join-Path $repo 'docker-compose.yml'
$profileCompose = Join-Path $repo "docker-compose.$profileName.yml"
$runDir = Join-Path $repo '.runtime/track'
$tunnelState = Join-Path $runDir 'tunnel.json'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$composeArgs = @()
$settings = @{}

function Show-Help {
    @'
Track Children | Windows PowerShell

  .\track.ps1 setup             Create local configuration and check tools
  .\track.ps1 start             Start local services
  .\track.ps1 status            Check services, settings and migration history
  .\track.ps1 logs backend      Show recent backend logs  (-Follow to follow)
  .\track.ps1 stop              Stop services and keep volumes
  .\track.ps1 apk -Release      Build and update the signed Android app with direct video uploads on production

  Add -Live to manage the live stack. Example: .\track.ps1 start -Live
  Add -SharedAiDatabase after preparing the shared AI schema.
  TRACK_SHARED_AI_ENABLED in the profile file preserves the selected mode.
  Use -LegacyAiDatabase for an explicit rollback after checking the data.
  deploy   Build and apply updated container images
  migrate  Apply schema changes explicitly (-Target backend|ai|all)
  apk      Supports -DeviceId, -NoInstall, -ApiBaseUrl, -VideoUploadBaseUrl and -VideoUploadTiming

  See README.md for first-time setup and docs/DEPLOYMENT_GUIDE.md for live.
'@
}

function Get-Tool($Name) {
    $tool = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $tool) { throw "Missing $Name. See docs/DEPLOYMENT_GUIDE.md." }
    return $tool.Source
}

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}

function Write-Configuration {
    if (Test-Path -LiteralPath $configFile) {
        Write-Host "Configuration already exists: .env.$profileName"
        return
    }
    $legacy = Join-Path $repo '.env'
    if ($Live -and (Test-Path -LiteralPath $legacy -PathType Leaf)) {
        Copy-Item -LiteralPath $legacy -Destination $configFile
        Write-Host 'Copied existing .env to .env.live. Review the live values before starting.'
        return
    }
    $template = Get-Content -LiteralPath "$configFile.example" -Raw -Encoding UTF8
    if (-not $Live) {
        foreach ($name in @('AUTH_SECRET', 'AUTH_OTP_SECRET', 'AI_SERVICE_TOKEN')) {
            $template = $template -replace "(?m)^${name}=(?=\r?$)", "$name=$(New-Secret)"
        }
    }
    [IO.File]::WriteAllText($configFile, $template, $utf8)
    Write-Host "Created .env.$profileName."
}

function Read-TrackValue($File, $Name) {
    if (-not (Test-Path -LiteralPath $File -PathType Leaf)) { return }
    $match = Get-Content -LiteralPath $File -Encoding UTF8 |
        Select-String -Pattern "^\s*${Name}\s*=\s*(.*?)\s*$" |
        Select-Object -Last 1
    if ($match) { return $match.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'") }
}

function Invoke-Apk {
    Get-Tool flutter | Out-Null
    $url = $ApiBaseUrl
    if (-not $url) {
        $url = 'http://127.0.0.1:18000/api/v1'
        if ($Release -or $Live) {
            $public = Read-TrackValue (Join-Path $repo '.env.live') 'TRACK_API_URL'
            if (-not $public) { $public = 'https://api.trackchildren.tech' }
            $url = $public.TrimEnd('/') + '/api/v1'
        }
    }
    $uri = $null
    $mediaPort = if ([Uri]::TryCreate($url, [UriKind]::Absolute, [ref]$uri) -and
        $uri.IsLoopback -and $uri.Port -eq 18000) { 19000 } else { 0 }
    if (-not (Test-Path -LiteralPath (Join-Path $repo 'mobile/.dart_tool/package_config.json'))) {
        Push-Location (Join-Path $repo 'mobile')
        try {
            & flutter pub get
            if ($LASTEXITCODE) { throw 'Flutter dependency installation failed.' }
        } finally { Pop-Location }
    }
    & (Join-Path $repo 'scripts/build-mobile.ps1') -ApiBaseUrl $url -Release:$Release `
        -NoInstall:$NoInstall -DeviceId $DeviceId -MediaPort $mediaPort `
        -VideoUploadTiming:$VideoUploadTiming -VideoUploadBaseUrl $VideoUploadBaseUrl
}

function Test-Enabled($Value) {
    return ([string]$Value -in @('true','1','on','yes','t','y'))
}

function Test-LiveOrigin($Url) {
    $parsed = $null
    return [Uri]::TryCreate($Url, [UriKind]::Absolute, [ref]$parsed) -and
        $parsed.Scheme -eq 'https' -and -not $parsed.IsLoopback -and
        $parsed.AbsolutePath -eq '/' -and -not ($parsed.Query -or $parsed.Fragment -or $parsed.UserInfo)
}

function Invoke-Compose {
    & $docker compose @composeArgs @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed: $($args[0]) (exit $LASTEXITCODE)." }
}

function Get-ProfileIssues {
    param([switch]$ForTunnel)
    $issues = [Collections.Generic.List[string]]::new()
    $backend = $rendered.services.backend.environment
    $ai = $rendered.services.'ai-service'.environment
    if ([string]$backend.AUTH_SECRET -and $backend.AUTH_SECRET.Length -ge 32) {
        if ($Live -and $backend.AUTH_OTP_SECRET -ceq $backend.AUTH_SECRET) {
            $issues.Add('AUTH_OTP_SECRET must differ from AUTH_SECRET.')
        }
    } else { $issues.Add('AUTH_SECRET must contain at least 32 characters.') }
    if ([string]::IsNullOrWhiteSpace($backend.AI_SERVICE_TOKEN)) {
        $issues.Add('Set AI_SERVICE_TOKEN in the selected environment file.')
    }
    if ($SharedAiDatabase -and [string]::IsNullOrWhiteSpace($settings.TRACK_SHARED_AI_DATABASE_URL)) {
        $issues.Add('Set TRACK_SHARED_AI_DATABASE_URL in the selected environment file.')
    }
    foreach ($key in @('TRACK_DB_PASSWORD', 'TRACK_AI_DB_PASSWORD')) {
        if ($settings[$key] -and $settings[$key] -notmatch '^[A-Za-z0-9._~-]+$') {
            $issues.Add("$key must contain only URI-safe characters (letters, numbers, dot, underscore, hyphen, tilde).")
        }
    }
    $legalMount = $rendered.services.backend.volumes |
        Where-Object target -eq '/app/local-config/legal-documents.local.json' | Select-Object -First 1
    if (-not (Test-Path -LiteralPath $legalMount.source -PathType Leaf)) {
        $issues.Add('LEGAL_DOCUMENTS_FILE does not point to an existing file.')
    }
    if (Test-Enabled $settings.TRACK_NOTIFICATIONS) {
        $firebase = $rendered.services.'notification-worker'.volumes | Select-Object -First 1
        if (-not (Test-Path -LiteralPath $firebase.source -PathType Leaf)) {
            $issues.Add('FIREBASE_SERVICE_ACCOUNT_FILE does not point to an existing file.')
        }
    }
    if ($Live) {
        foreach ($flag in @('DEV_AUTH', 'AUTH_SKIP_OTP', 'AUTH_OTP_PREVIEW')) {
            if (Test-Enabled $backend.$flag) { $issues.Add("Disable $flag for live.") }
        }
        if (Test-Enabled $backend.AUTH_V2_ENABLED) {
            if (([string]$backend.AUTH_OTP_SECRET).Length -lt 32) {
                $issues.Add('AUTH_OTP_SECRET must contain at least 32 characters when Auth v2 is enabled.')
            }
            if ($backend.LEGAL_DOCUMENTS_PATH -ne $legalMount.target) {
                $issues.Add('Set LEGAL_DOCUMENTS_PATH to /app/local-config/legal-documents.local.json for live Auth v2.')
            }
            $providerKeys = @{
                smtp2go = @('SMTP2GO_API_KEY', 'SMTP2GO_SENDER_EMAIL')
                brevo = @('BREVO_API_KEY', 'BREVO_SENDER_EMAIL')
                resend = @('RESEND_API_KEY', 'RESEND_SENDER_EMAIL')
                webhook = @('EMAIL_WEBHOOK_URL', 'EMAIL_WEBHOOK_TOKEN')
            }
            foreach ($key in $providerKeys[[string]$backend.EMAIL_PROVIDER]) {
                if (-not $backend.$key) { $issues.Add("Set $key for the selected email provider.") }
            }
            if (-not $providerKeys.ContainsKey([string]$backend.EMAIL_PROVIDER)) {
                $issues.Add('EMAIL_PROVIDER must be smtp2go, brevo, resend or webhook for live Auth v2.')
            }
        }
        foreach ($url in @($liveApi, $liveAdmin, $backend.MINIO_PUBLIC_URL)) {
            if (-not (Test-LiveOrigin $url)) {
                $issues.Add('TRACK_API_URL, TRACK_ADMIN_URL and MINIO_PUBLIC_URL must be public HTTPS origins.')
                break
            }
        }
        if ($ForTunnel) {
            $serviceInstalled = Get-Service cloudflared -ErrorAction SilentlyContinue
            if (-not $serviceInstalled -and -not (Get-Cloudflared)) {
                $issues.Add('cloudflared was not found in PATH or the WinGet Links directory.')
            }
            if (-not $serviceInstalled -and -not (Test-Path -LiteralPath $tunnelConfig -PathType Leaf)) {
                $issues.Add('Cloudflare config.yml was not found. Set TRACK_TUNNEL_CONFIG or see the deployment guide.')
            }
            if ($tunnelName -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]*$') { $issues.Add('TRACK_TUNNEL_NAME is invalid.') }
        }
        if (Test-Enabled $ai.WORKER_ENABLED) {
            if ($ai.LLM_PROVIDER -eq 'gemini' -and -not $ai.GEMINI_API_KEY -or
                $ai.LLM_PROVIDER -eq 'claude' -and -not $ai.ANTHROPIC_API_KEY) {
                Write-Warning 'AI worker enabled without the selected cloud model API key.'
            }
        }
        if (-not $settings.TRACK_DB_PASSWORD -or -not $settings.TRACK_AI_DB_PASSWORD -or -not $settings.TRACK_MINIO_PASSWORD) {
            Write-Warning 'Live is using one or more legacy storage credentials. Coordinate rotation with the existing volumes.'
        }
    }
    return $issues.ToArray()
}

function Get-Cloudflared {
    $command = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $candidates = @('D:\cloudflared\cloudflared.exe')
    if ($env:LOCALAPPDATA) {
        $candidates = @(Join-Path $env:LOCALAPPDATA 'Microsoft/WinGet/Links/cloudflared.exe') + $candidates
    }
    return $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}

function Test-Http($Url, [int]$TimeoutSec = 10) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec -ErrorAction Stop
        return [int]$response.StatusCode -eq 200
    } catch { return $false }
}

function Get-ManagedTunnel {
    if (-not (Test-Path -LiteralPath $tunnelState -PathType Leaf)) { return }
    try {
        $state = Get-Content -LiteralPath $tunnelState -Raw | ConvertFrom-Json
        $process = Get-Process -Id $state.id -ErrorAction Stop
        if ($process.ProcessName -like 'cloudflared*' -and
            $process.StartTime.ToUniversalTime().Ticks -eq [long]$state.started) {
            return $process
        }
    } catch { return }
}

function Start-Tunnel {
    if (Test-Http "$liveApi/health") { return }
    $cloudService = Get-Service cloudflared -ErrorAction SilentlyContinue
    if ($cloudService) {
        if ($cloudService.Status -ne 'Running') {
            try { Start-Service cloudflared }
            catch { throw 'Could not start the cloudflared Windows Service. Check service status and administrator permissions.' }
        }
        return
    }
    if (Get-ManagedTunnel) { return }
    $binary = Get-Cloudflared
    New-Item -ItemType Directory -Path $runDir -Force | Out-Null
    $process = Start-Process -FilePath $binary -WindowStyle Hidden -PassThru `
        -ArgumentList @('tunnel', '--protocol', 'http2', '--config', ('"{0}"' -f $tunnelConfig), 'run', $tunnelName) `
        -RedirectStandardOutput (Join-Path $runDir 'tunnel.out.log') `
        -RedirectStandardError (Join-Path $runDir 'tunnel.err.log')
    $state = @{ id = $process.Id; started = [string]$process.StartTime.ToUniversalTime().Ticks }
    [IO.File]::WriteAllText($tunnelState, ($state | ConvertTo-Json -Compress), $utf8)
}

function Test-PublicEndpoints {
    $healthy = $true
    foreach ($endpoint in @("$liveApi/health", "$liveAdmin/", "$liveMedia/minio/health/live")) {
        $ok = $false
        for ($i = 0; $i -lt 3; $i++) {
            if (Test-Http $endpoint -TimeoutSec 12) { $ok = $true; break }
            Start-Sleep -Seconds 2
        }
        if ($ok) { Write-Host "OK  $endpoint" }
        else { Write-Warning "Unavailable: $endpoint"; $healthy = $false }
    }
    return $healthy
}

function Get-MigrationState($Spec) {
    $id = Invoke-Compose ps -q $Spec.Service | Select-Object -First 1
    if (-not $id) { return @{ Database = $Spec.Service; Error = 'database is not running' } }
    $psql = @('exec', '-T', '-e', 'PGOPTIONS=-c default_transaction_read_only=on', $Spec.Service,
        'psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-U', 'track_children', '-d', $Spec.Database, '-c')
    $ledger = if ($Spec.Ledger) { $Spec.Ledger } else { 'public.schema_migrations' }
    try {
        $history = Invoke-Compose @psql "SELECT to_regclass('$ledger') IS NOT NULL"
        $versions = @()
        if ($history -eq 't') {
            $versions = @(Invoke-Compose @psql "SELECT version FROM $ledger ORDER BY version")
        }
    } catch { return @{ Database = $Spec.Service; Error = 'cannot read migration history' } }
    $files = if ($Spec.Required) { $Spec.Required } else {
        @(Get-ChildItem -LiteralPath (Join-Path $repo $Spec.Folder) -File -Filter '*.sql' | Select-Object -ExpandProperty BaseName)
    }
    $label = if ($Spec.Label) { $Spec.Label } else { $Spec.Service }
    return @{
        Database = $label
        Pending = @($files | Where-Object { $_ -notin $versions } | Sort-Object)
        Unknown = @($versions | Where-Object { $_ -notin $files -and $_ -notin $Spec.Optional })
    }
}

function Show-MigrationState {
    $ok = $true
    foreach ($spec in $databases) {
        $state = Get-MigrationState $spec
        if ($state.Error) {
            Write-Warning "$($state.Database): $($state.Error)."
            $ok = $false
            continue
        }
        if ($state.Pending -or $state.Unknown) {
            $ok = $false
            if ($state.Pending) { Write-Warning "$($state.Database) pending: $($state.Pending -join ', ')" }
            if ($state.Unknown) { Write-Warning "$($state.Database) migrations absent from this checkout: $($state.Unknown -join ', ')" }
        } else { Write-Host "$($state.Database): migrations up to date." }
    }
    return $ok
}

function Start-Stack {
    $issues = @(Get-ProfileIssues -ForTunnel:$Live)
    if ($issues.Count) { throw ($issues -join [Environment]::NewLine) }
    if ($Live -and -not (Get-Service cloudflared -ErrorAction SilentlyContinue)) {
        & (Get-Cloudflared) tunnel --config $tunnelConfig ingress validate
        if ($LASTEXITCODE -ne 0) { throw 'Cloudflare ingress configuration did not validate.' }
    }
    $dbServices = @($databases | ForEach-Object { $_.Service } | Select-Object -Unique)
    Invoke-Compose up -d --wait --wait-timeout 90 @dbServices
    if (-not (Show-MigrationState)) {
        if ($SharedAiDatabase) {
            throw 'Review backend and shared AI migration status. See docs/database/SHARED_AI_DATABASE.md.'
        }
        $suffix = if ($Live) { ' -Live' } else { '' }
        throw "Review the migration status above. Run .\track.ps1 migrate$suffix for pending migrations."
    }
    $upArgs = @('up', '-d', '--wait', '--wait-timeout', '180')
    if ($Action -eq 'deploy') { $upArgs += '--build' }
    Invoke-Compose @upArgs
    Test-DatabaseConnections
    $apiPort = if ($Live) { 8000 } else { 18000 }
    $adminPort = if ($Live) { 5173 } else { 15173 }
    if (-not (Test-Http "http://127.0.0.1:$adminPort/api/backend/health")) {
        throw 'Admin Web is up, but its Backend proxy failed.'
    }
    if ((Test-Enabled $rendered.services.backend.environment.AUTH_V2_ENABLED) -and
        -not (Test-Http "http://127.0.0.1:$apiPort/api/v1/auth/v2/documents")) {
        throw 'Auth v2 is enabled, but its public documents endpoint failed. Check Backend configuration and logs.'
    }
    if ($Live) {
        Start-Tunnel
        for ($attempt = 0; $attempt -lt 12; $attempt++) {
            if (Test-Http "$liveApi/health") { break }
            Start-Sleep -Seconds 2
        }
        if (-not (Test-PublicEndpoints)) {
            throw 'Docker is up, but a public endpoint failed. Check .runtime/track/tunnel.err.log or the Windows Service.'
        }
    } else {
        Write-Host 'API: http://127.0.0.1:18000/health'
        Write-Host 'Admin: http://127.0.0.1:15173/'
    }
}

function Test-DatabaseConnections {
    try {
        Invoke-Compose exec -T backend python -c "from app.core.database import transaction; exec('with transaction() as db: db.execute(\'SELECT 1\')')"
        Invoke-Compose exec -T ai-service python -c "from app.core.db import connect; exec('with connect() as db: db.execute(\'SELECT 1\')')"
    } catch {
        throw 'An application could not connect to its PostgreSQL database. Check database credentials and logs.'
    }
    Write-Host 'Backend and AI Service can connect to PostgreSQL.'
}

if ($Action -eq 'help') { Show-Help; return }
if ($Action -eq 'apk') { Invoke-Apk; return }
if ($Service -and ($Action -ne 'logs' -or $Service -notmatch '^[a-z][a-z0-9-]*$')) {
    throw 'Pass a Compose service name only to logs, for example: .\track.ps1 logs backend'
}

$docker = Get-Tool docker
$composeVersion = & $docker compose version --short
if ($LASTEXITCODE -ne 0 -or $composeVersion -notmatch '(\d+\.\d+\.\d+)') {
    throw 'Docker Compose 2.24.4 or newer is required.'
}
if ([version]$Matches[1] -lt [version]'2.24.4') { throw 'Docker Compose 2.24.4 or newer is required.' }
if ($Action -eq 'setup') { Write-Configuration }
if (-not (Test-Path -LiteralPath $configFile -PathType Leaf)) {
    $suffix = if ($Live) { ' -Live' } else { '' }
    throw "Missing .env.$profileName. Run .\track.ps1 setup$suffix first."
}
if ($SharedAiDatabase -and $LegacyAiDatabase) {
    throw 'Choose at most one of -SharedAiDatabase and -LegacyAiDatabase.'
}
if (-not $LegacyAiDatabase -and (Test-Enabled (Read-TrackValue $configFile 'TRACK_SHARED_AI_ENABLED'))) {
    $SharedAiDatabase = $true
}

$composeArgs = @('--project-directory', $repo, '-p', $project, '--env-file', $configFile,
    '-f', $baseCompose, '-f', $profileCompose)
$databases = @(
    @{ Service = 'db'; Database = 'track_children'; Folder = 'backend/migrations'; Target = 'backend' },
    @{ Service = 'ai-db'; Database = 'track_children_ai'; Folder = 'ai-service/migrations'; Target = 'ai' }
)

if ($SharedAiDatabase) {
    $databases[1] = @{
        Service = 'db'; Database = 'track_children'; Label = 'db / ai_vision'
        Ledger = 'ai_vision.schema_migrations'; Target = 'ai'
        Required = @('004_diary_video_insights', '005_kdst_assessment',
                     '006_progress_reviews', '007_child_deletion', '007_progress_reviews_all_activities')
        Optional = @('001_relations_shared')
    }
} else {
    $composeArgs += @('--profile', 'legacy-ai-db')
}

# The selected environment file wins over inherited values used in Compose interpolation.
$substitutions = [regex]::Matches((Get-Content -LiteralPath @($baseCompose, $profileCompose) -Raw) -join "`n", '\$\{([A-Z_][A-Z0-9_]*)') |
    ForEach-Object { $_.Groups[1].Value }
$isolatedNames = @($substitutions) + @('TRACK_NOTIFICATIONS','TRACK_API_URL','TRACK_ADMIN_URL',
    'TRACK_TUNNEL_CONFIG','TRACK_TUNNEL_NAME','CLOUDFLARED_CONFIG_FILE','COMPOSE_PROFILES','COMPOSE_REMOVE_ORPHANS')
$savedEnvironment = @{}
try {
    foreach ($name in ($isolatedNames | Select-Object -Unique)) {
        $item = Get-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
        if ($item) {
            $savedEnvironment[$name] = $item.Value
            Remove-Item -LiteralPath "Env:$name"
        }
    }
    foreach ($value in (Invoke-Compose config --environment)) {
        $key, $entry = $value -split '=', 2
        if ($entry -ne $null) { $settings[$key] = $entry }
    }
    if ($SharedAiDatabase) {
        $env:TRACK_AI_SHARED_DATABASE = 'true'
        if ($settings.TRACK_SHARED_AI_DATABASE_URL) {
            $env:TRACK_AI_DATABASE_URL = $settings.TRACK_SHARED_AI_DATABASE_URL
        }
    } else {
        $aiPassword = if ($settings.TRACK_AI_DB_PASSWORD) { $settings.TRACK_AI_DB_PASSWORD } else { 'track_children_dev' }
        $env:TRACK_AI_DATABASE_URL = "postgresql://track_children:${aiPassword}@ai-db:5432/track_children_ai"
        $env:TRACK_AI_SHARED_DATABASE = 'false'
    }
    $rendered = (Invoke-Compose --profile '*' config --format json) -join "`n" | ConvertFrom-Json
    if (Test-Enabled $settings.TRACK_NOTIFICATIONS) { $composeArgs += @('--profile', 'notifications') }
    if (Test-Enabled $rendered.services.backend.environment.AUTH_V2_ENABLED) {
        $composeArgs += @('--profile', 'auth-v2')
    }
    if ($Live) {
        $liveApi = if ($settings.TRACK_API_URL) { $settings.TRACK_API_URL.TrimEnd('/') } else { 'https://api.trackchildren.tech' }
        $liveAdmin = if ($settings.TRACK_ADMIN_URL) { $settings.TRACK_ADMIN_URL.TrimEnd('/') } else { 'https://admin.trackchildren.tech' }
        $liveMedia = ([string]$rendered.services.backend.environment.MINIO_PUBLIC_URL).TrimEnd('/')
        $tunnelName = if ($settings.TRACK_TUNNEL_NAME) { $settings.TRACK_TUNNEL_NAME } else { 'trackchildren-tunnel' }
        $tunnelConfig = Join-Path $env:USERPROFILE '.cloudflared/config.yml'
        $customConfig = $settings.TRACK_TUNNEL_CONFIG
        if (-not $customConfig) { $customConfig = $settings.CLOUDFLARED_CONFIG_FILE }
        if ($customConfig) {
            if (-not [IO.Path]::IsPathRooted($customConfig)) { $customConfig = Join-Path $repo $customConfig }
            if ($settings.TRACK_TUNNEL_CONFIG -or (Test-Path -LiteralPath $customConfig -PathType Leaf)) {
                $tunnelConfig = $customConfig
            }
        }
    }

    switch ($Action) {
        'setup' {
            foreach ($issue in (Get-ProfileIssues -ForTunnel:$Live)) { Write-Warning $issue }
            Get-Tool python | Out-Null
            if ($Live) { Write-Host 'Review .env.live, then run .\track.ps1 status -Live.' }
            else { Write-Host 'For a fresh database: .\track.ps1 migrate -ApproveAuthCompaction, then .\track.ps1 start.' }
        }
        { $_ -in 'start', 'deploy' } { Start-Stack }
        'status' {
            Write-Host "Compose project: $project"
            $issues = @(Get-ProfileIssues -ForTunnel:$Live)
            foreach ($issue in $issues) { Write-Warning $issue }
            Invoke-Compose --profile '*' ps --all
            [void](Show-MigrationState)
            if ($Live) {
                $cloudService = Get-Service cloudflared -ErrorAction SilentlyContinue
                if ($cloudService) { Write-Host "Cloudflare Windows Service: $($cloudService.Status)" }
                elseif (Get-ManagedTunnel) { Write-Host 'Cloudflare connector started by track.ps1 is running.' }
                else { Write-Host 'Cloudflare connector may be managed outside track.ps1.' }
                $publicReady = $false
                if ((Test-LiveOrigin $liveApi) -and (Test-LiveOrigin $liveAdmin) -and (Test-LiveOrigin $liveMedia)) {
                    $publicReady = Test-PublicEndpoints
                }
                if (-not $publicReady) { Write-Warning 'Live public readiness has not been confirmed.' }
            } else {
                $apiReady = Test-Http 'http://127.0.0.1:18000/health'
                $adminReady = Test-Http 'http://127.0.0.1:15173/'
                $aiReady = Test-Http 'http://127.0.0.1:18001/health'
                Write-Host "Local HTTP: backend=$apiReady admin=$adminReady ai=$aiReady"
            }
        }
        'logs' {
            $logArgs = @('logs', '--tail', '100')
            if ($Follow) { $logArgs += '--follow' }
            if ($Service) { $logArgs += $Service }
            Invoke-Compose --profile '*' @logArgs
        }
        'stop' {
            if ($Live) {
                $process = Get-ManagedTunnel
                if ($process) { Stop-Process -InputObject $process -ErrorAction Stop }
            }
            Invoke-Compose --profile '*' stop
        }
        'migrate' {
            if ($SharedAiDatabase -and $Target -eq 'ai') {
                throw 'Use scripts/merge_ai_database.py to migrate shared AI. See docs/database/SHARED_AI_DATABASE.md.'
            }
            if ($Target -eq 'ai' -and $ApproveAuthCompaction) {
                throw '-ApproveAuthCompaction applies to backend migrations.'
            }
            $selected = @($databases | Where-Object {
                ($Target -eq 'all' -or $_.Target -eq $Target) -and
                (-not $SharedAiDatabase -or $_.Target -eq 'backend')
            })
            $dbArgs = @('up','-d','--wait','--wait-timeout','90') + @($selected | ForEach-Object { $_.Service })
            Invoke-Compose @dbArgs
            foreach ($spec in $selected) {
                $id = Invoke-Compose ps -q $spec.Service | Select-Object -First 1
                if (-not $id) { throw "No running container for $($spec.Service)." }
                & (Join-Path $repo 'scripts/migrate.ps1') -Target $spec.Target -Container $id `
                    -ApproveAuthCompaction:($ApproveAuthCompaction -and $spec.Target -eq 'backend')
            }
        }
    }
} finally {
    Remove-Item -LiteralPath 'Env:TRACK_AI_DATABASE_URL', 'Env:TRACK_AI_SHARED_DATABASE' -ErrorAction SilentlyContinue
    foreach ($name in $savedEnvironment.Keys) {
        Set-Item -LiteralPath "Env:$name" -Value $savedEnvironment[$name]
    }
}
