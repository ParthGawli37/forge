<#
FORGE in one command on a Windows PC (Docker Desktop).

  forge            start FORGE (first run builds it) and open it in the browser
  forge stop       stop FORGE; your data stays
  forge status     show the containers
  forge logs       follow the API log (Ctrl+C to leave)
  forge update     get the latest code, rebuild and restart
  forge help       this text

The first run writes .env.demo next to this repo with random passwords, a provider-key
encryption key and local mode (no login page, reachable only from this computer). An existing
.env.demo is kept; only a missing encryption key is added.
#>
param([string]$Command = "start")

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
    & docker info *> $null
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
            "PROVIDER_KEYS_ENCRYPTION_KEY=$(New-Secret 32)"
        )
        Set-Content -Path $EnvFile -Value $lines -Encoding ascii
        return
    }
    $content = Get-Content $EnvFile
    if (-not ($content | Where-Object { $_ -match '^\s*PROVIDER_KEYS_ENCRYPTION_KEY=\S' })) {
        Say "Adding a provider-key encryption key to .env.demo, so model keys can be saved."
        Add-Content -Path $EnvFile -Value "PROVIDER_KEYS_ENCRYPTION_KEY=$(New-Secret 32)" -Encoding ascii
    }
}

function Get-Url {
    $line = Get-Content $EnvFile | Where-Object { $_ -match '^\s*HTTP_PORT=' } | Select-Object -Last 1
    $port = "80"
    if ($line) { $port = ($line -split "=", 2)[1].Trim().Split(":")[-1] }
    if ($port -eq "80") { return "http://localhost" }
    return "http://localhost:$port"
}

function Start-Forge([switch]$Build) {
    Start-Docker
    Initialize-EnvFile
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
            Say "Stopped. Your data is kept; run forge to start again."
        }
        "status" { Start-Docker; & docker @Compose ps }
        "logs" { Start-Docker; & docker @Compose logs -f --tail 100 api }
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
