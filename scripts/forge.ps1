<#
FORGE in one command on a Windows PC (Docker Desktop).

  forge            start FORGE (first run builds it) and open it in the browser
  forge stop       stop FORGE; your data stays
  forge status     show the containers
  forge logs       follow the API log (Ctrl+C to leave)
  forge update     get the latest code, rebuild and restart
  forge alerts on  read WhatsApp alerts that Phone Link shows on this PC, also after a restart
  forge alerts off stop reading them
  forge phone on   let your phone send WhatsApp messages here over your Wi-Fi
  forge phone off  close that way in
  forge help       this text

The first run writes .env.demo next to this repo with random passwords, a pairing
secret for forge-agent and local mode (no login page, reachable only from this computer). An existing
.env.demo is kept; only a missing pairing secret is added.
#>
param([string]$Command = "start", [string]$Choice = "")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root ".env.demo"
$Compose = @("compose", "-f", (Join-Path $Root "compose.prod.yml"), "--env-file", $EnvFile)

$Usage = @"
forge            start FORGE (the first run builds it) and open it in the browser
forge stop       stop FORGE; your data stays
forge status     show the containers
forge logs       follow the API log (Ctrl+C to leave)
forge update     get the latest code, rebuild and restart
forge alerts on  read WhatsApp alerts that Phone Link shows on this PC, also after a restart
forge alerts off stop reading them
forge phone on   let your phone send WhatsApp messages here over your Wi-Fi
forge phone off  close that way in
forge help       this text
"@

function Say($text) { Write-Host "FORGE: $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "FORGE: $text" -ForegroundColor Red; exit 1 }

function New-Secret([int]$bytes = 24) {
    $buffer = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    # URL-safe base64, the format the encryption key needs.
    return [Convert]::ToBase64String($buffer).Replace("+", "-").Replace("/", "_")
}

function Test-Docker {
    # Windows PowerShell 5.1 turns a native command's redirected stderr into an error record,
    # which "Stop" would make fatal; a failed probe only means Docker isn't ready yet.
    $ErrorActionPreference = "Continue"
    try { & docker info *> $null } catch { return $false }
    return $LASTEXITCODE -eq 0
}

function Start-Docker {
    if (Test-Docker) { return }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Fail "Docker isn't installed. Install Docker Desktop from https://www.docker.com/products/docker-desktop/ and run forge again."
    }
    $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (Test-Path $desktop) {
        Say "Starting Docker Desktop..."
        Start-Process $desktop | Out-Null
    } else {
        Say "Please start Docker Desktop."
    }
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 3
        if (Test-Docker) { Say "Docker is ready."; return }
    }
    Fail "Docker didn't start within 3 minutes. Open Docker Desktop, wait for it to say it's running, then run forge again."
}

# The value Compose will use: a variable set in this shell wins over .env.demo, and in the
# file the last assignment wins. Compose syntax: "NAME=value" or "NAME: value", an "export "
# prefix, quotes, and " # comment" after an unquoted value.
function Get-Setting([string]$name) {
    $fromShell = [Environment]::GetEnvironmentVariable($name)
    if ($null -ne $fromShell) { return $fromShell.Trim() }
    if (-not (Test-Path $EnvFile)) { return $null }
    $pattern = '^\s*(export\s+)?' + [regex]::Escape($name) + '\s*[=:](.*)$'
    $value = $null
    foreach ($line in Get-Content $EnvFile) {
        if ($line -notmatch $pattern) { continue }
        $raw = $Matches[2].Trim()
        if ($raw -match '^"([^"]*)"' -or $raw -match "^'([^']*)'") { $value = $Matches[1] }
        else { $value = ($raw -replace '\s+#.*$', '').Trim() }
    }
    return $value
}

function Initialize-EnvFile {
    if (-not (Test-Path $EnvFile)) {
        Say "First run: writing .env.demo (local mode, random passwords)."
        $lines = @(
            "POSTGRES_USER=forge",
            "POSTGRES_PASSWORD=$(New-Secret)",
            "POSTGRES_DB=forge",
            "APP_DB_USER=forge_app",
            "APP_DB_PASSWORD=$(New-Secret)",
            "SITE_ADDRESS=:80",
            "SESSION_COOKIE_SECURE=false",
            "HTTP_PORT=127.0.0.1:8080",
            "HTTPS_PORT=127.0.0.1:8443",
            "LOCAL_MODE=true",
            "LOCAL_OWNER_NAME=$env:USERNAME",
            "AGENT_LINK_SECRET=$(New-Secret 32)"
        )
        Set-Content -Path $EnvFile -Value $lines -Encoding ascii
        return
    }
    if (-not (Get-Setting "AGENT_LINK_SECRET")) {
        Say "Adding a pairing secret to .env.demo. Connect your PC again with the command on the Your PC page."
        $raw = Get-Content -Path $EnvFile -Raw
        $separator = if ($raw -and -not $raw.EndsWith("`n")) { "`r`n" } else { "" }
        Add-Content -Path $EnvFile -Value "${separator}AGENT_LINK_SECRET=$(New-Secret 32)" -Encoding ascii
    }
}

# Local mode has no login page, so it must only be reachable from this computer.
function Assert-LoopbackOnly {
    if ((Get-Setting "LOCAL_MODE") -notmatch '^(?i:true|1|yes|on)$') { return }
    foreach ($name in "HTTP_PORT", "HTTPS_PORT") {
        $value = Get-Setting $name
        if (-not $value) { $value = "(all addresses)" }
        if ($value -notmatch '^(127\.0\.0\.1|localhost|\[::1\]):\d+$') {
            Fail "LOCAL_MODE=true has no login, but $name is $value, so other computers could open FORGE. Set $name=127.0.0.1:<port> in .env.demo (and in this window, if you set it here), or turn LOCAL_MODE off."
        }
    }
}

function Get-Url {
    $value = Get-Setting "HTTP_PORT"
    $port = "80"
    if ($value) { $port = $value.Split(":")[-1] }
    if ($port -eq "80") { return "http://localhost" }
    return "http://localhost:$port"
}

# Files from imported chats go to Forge inside this user's Downloads folder, wherever that is.
function Initialize-FilesFolder {
    if (Get-Setting "FORGE_FILES_PATH") { return }
    $downloads = $null
    try { $downloads = (New-Object -ComObject Shell.Application).Namespace("shell:Downloads").Self.Path } catch { }
    if (-not $downloads) { $downloads = Join-Path $HOME "Downloads" }
    $folder = Join-Path $downloads "Forge"
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $env:FORGE_FILES_PATH = $folder
}

# The reader runs without a window as this user. A shortcut in the Startup folder starts it with Windows.
$AlertsScript = Join-Path $PSScriptRoot "alerts.ps1"
$AlertsArgs = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$AlertsScript`""

function Get-AlertsShortcut { Join-Path ([Environment]::GetFolderPath("Startup")) "FORGE alerts.lnk" }

function Stop-Alerts {
    Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains("`"$AlertsScript`"") } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Start-Alerts {
    Stop-Alerts # after an update the old script may still run
    Start-Process powershell.exe -ArgumentList $AlertsArgs -WindowStyle Hidden | Out-Null
}

function Set-Alerts([bool]$on) {
    $shortcut = Get-AlertsShortcut
    if (-not $on) {
        Stop-Alerts
        if (Test-Path $shortcut) { Remove-Item $shortcut }
        return
    }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    $link.TargetPath = Join-Path $PSHOME "powershell.exe"
    $link.Arguments = $AlertsArgs
    $link.WindowStyle = 7 # minimised, until the script hides itself
    $link.Description = "Passes WhatsApp alerts on this PC to FORGE"
    $link.Save()
    Start-Alerts
}

# Only the phone's own path is served on this port, and only messages sealed with its key are read.
function Set-PhoneAccess([bool]$on) {
    Initialize-EnvFile
    $value = if ($on) { "0.0.0.0:8090" } else { "127.0.0.1:8090" }
    $lines = @(Get-Content $EnvFile | Where-Object { $_ -notmatch '^\s*(export\s+)?PHONE_PORT\s*[=:]' })
    Set-Content -Path $EnvFile -Value ($lines + "PHONE_PORT=$value") -Encoding ascii
}

# Where the phone finds this computer: its name, then its addresses in the local network.
function Initialize-PhoneAddresses {
    $env:PHONE_ADDRESSES = ""
    $value = Get-Setting "PHONE_PORT"
    if (-not $value -or $value -match '^(127\.0\.0\.1|localhost|\[::1\]):') { return }
    $port = $value.Split(":")[-1]
    $found = @("$env:COMPUTERNAME.local")
    try {
        $found += Get-NetIPConfiguration |
            Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq "Up" } |
            ForEach-Object { $_.IPv4Address.IPAddress }
    } catch { }
    $env:PHONE_ADDRESSES = ($found | ForEach-Object { "${_}:$port" }) -join ","
}

function Start-Forge([switch]$Build) {
    Start-Docker
    Initialize-EnvFile
    Initialize-FilesFolder
    Initialize-PhoneAddresses
    Assert-LoopbackOnly
    $images = & docker images -q forge-api:latest
    $upArgs = @("up", "-d", "--wait", "--wait-timeout", "300")
    $services = @("db", "api", "web") # migrate runs first as their dependency, as in CI
    if ($Build -or -not $images) {
        Say "Building FORGE (the first time takes a few minutes)..."
        $upArgs += "--build"
    } else {
        Say "Starting FORGE..."
    }
    & docker @Compose @upArgs @services
    if ($LASTEXITCODE -ne 0) {
        Fail "FORGE didn't start. See what went wrong with: forge logs"
    }
    if (Test-Path (Get-AlertsShortcut)) { Start-Alerts }
    $url = Get-Url
    Say "FORGE is running at $url"
    try { Start-Process $url | Out-Null } catch { Say "Open $url in your browser." }
}

Push-Location $Root
try {
    switch ($Command.ToLower()) {
        "start" { Start-Forge }
        "stop" {
            Start-Docker
            & docker @Compose down
            if ($LASTEXITCODE -ne 0) { Fail "FORGE didn't stop. See what is still running with: forge status" }
            Say "Stopped. Your data is kept; run forge to start again."
        }
        "status" { Start-Docker; & docker @Compose ps }
        "logs" { Start-Docker; & docker @Compose logs -f --tail 100 api }
        "alerts" {
            if ($Choice -notin "on", "off") { Fail "Use forge alerts on or forge alerts off." }
            Initialize-EnvFile
            Set-Alerts ($Choice -eq "on")
            if ($Choice -eq "on") { Say "Reading WhatsApp alerts. Pick your chats on the Today page." }
            else { Say "WhatsApp alerts are no longer read." }
        }
        "phone" {
            if ($Choice -notin "on", "off") { Fail "Use forge phone on or forge phone off." }
            Set-PhoneAccess ($Choice -eq "on")
            Start-Forge
            if ($Choice -eq "on") { Say "Now connect your phone on the Today page." }
            else { Say "Your phone can't reach FORGE any more." }
        }
        "update" {
            Say "Getting the latest code..."
            & git -C $Root pull --ff-only
            if ($LASTEXITCODE -ne 0) { Fail "git pull failed; your local changes are untouched." }
            Start-Forge -Build
        }
        { $_ -in "help", "-h", "--help", "/?" } { Write-Host $Usage }
        default { Fail "Unknown command '$Command'. Try: forge help" }
    }
} finally {
    Pop-Location
}
