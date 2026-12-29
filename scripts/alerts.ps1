<#
Reads the WhatsApp alerts that Microsoft Phone Link shows on this PC and passes them to FORGE on
this same PC. Started by "forge alerts on", without a window.

Other alerts are not looked at beyond the name of their app and the word WhatsApp. FORGE first gets
only an alert's title, and asks for its words when that chat is ticked on the Today page. Nothing
is written to a file.
#>
param([switch]$TestMode) # tests define their own Get-Alerts and call the functions below

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PhoneLink = "Microsoft.YourPhone_*"
$Apps = @("WhatsApp", "WhatsApp Business")
$LastAlert = $null      # when any alert came from the phone
$AskAgainSeconds = 20  # a chat may have been ticked meanwhile
$HeartbeatSeconds = 60 # tells the Today page that this is running

function Get-FileSetting([string]$name) {
    $file = Join-Path $Root ".env.demo"
    if (-not (Test-Path $file)) { return $null }
    $value = $null
    foreach ($line in Get-Content $file) {
        if ($line -match ('^\s*(?:export\s+)?' + [regex]::Escape($name) + '\s*[=:]\s*(.*)$')) {
            $raw = $Matches[1].Trim()
            if ($raw -match '^"([^"]*)"' -or $raw -match "^'([^']*)'") { $value = $Matches[1] }
            else { $value = ($raw -replace '\s+#.*$', '').Trim() }
        }
    }
    return $value
}

function Get-Token([string]$secret) {
    $hmac = New-Object System.Security.Cryptography.HMACSHA256
    $hmac.Key = [Text.Encoding]::UTF8.GetBytes($secret)
    $hash = $hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes("forge-alerts-1"))
    return -join ($hash | ForEach-Object { $_.ToString("x2") })
}

function Get-Endpoint {
    $value = Get-FileSetting "HTTP_PORT"
    $port = if ($value) { $value.Split(":")[-1] } else { "80" }
    return "http://localhost:$port/api/v1/alerts"
}

# Windows' own list of alerts, as simple objects. Only WhatsApp's are returned.
function Get-Alerts {
    $all = Wait-For ($script:Listener.GetNotificationsAsync([Windows.UI.Notifications.NotificationKinds]::Toast)) $script:ListType
    foreach ($one in $all) {
        try {
            if ($one.AppInfo.AppUserModelId -notlike $PhoneLink) { continue }
            if ($null -eq $script:LastAlert -or $one.CreationTime -gt $script:LastAlert) { $script:LastAlert = $one.CreationTime }
            $texts = @($one.Notification.Visual.Bindings | ForEach-Object { $_.GetTextElements() } | ForEach-Object { $_.Text })
        } catch { continue } # some apps' alerts can't be read, or it is gone already
        if ($texts.Count -lt 3 -or $texts[0].Trim() -notin $Apps) { continue }
        [pscustomobject]@{
            Id = [long]$one.Id
            At = $one.CreationTime.ToLocalTime().ToString("o")
            Title = $texts[1]
            Text = ($texts[2..($texts.Count - 1)] -join "`n")
        }
    }
}

function Wait-For($operation, [Type]$type) {
    $task = $script:AsTask.MakeGenericMethod($type).Invoke($null, @($operation))
    if (-not $task.Wait(15000)) { throw "Windows didn't answer." }
    return $task.Result
}

function Connect-Listener {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    [Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.UI.Notifications.UserNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.UI.Notifications.NotificationKinds, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    $script:AsTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    $script:ListType = [System.Collections.Generic.IReadOnlyList[Windows.UI.Notifications.UserNotification]]
    $script:Listener = [Windows.UI.Notifications.Management.UserNotificationListener]::Current
    $access = Wait-For ($script:Listener.RequestAccessAsync()) ([Windows.UI.Notifications.Management.UserNotificationListenerAccessStatus])
    return "$access" -eq "Allowed"
}

# Whether the phone is connected can't be seen, only whether Phone Link runs.
function Test-PhoneLink {
    return [bool](Get-Process -Name "PhoneExperienceHost" -ErrorAction SilentlyContinue)
}

# Returns FORGE's answer, or nothing when it isn't running.
function Send-Alerts([string]$url, [string]$token, $alerts) {
    $body = @{ alerts = @($alerts); link_open = (Test-PhoneLink) }
    if ($null -ne $script:LastAlert) { $body.last_alert_at = $script:LastAlert.ToLocalTime().ToString("o") }
    $json = ConvertTo-Json -Compress -Depth 4 -InputObject $body
    $headers = @{ Authorization = "Bearer $token" }
    try {
        return Invoke-RestMethod -Method Post -Uri $url -Headers $headers -TimeoutSec 30 `
            -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($json))
    } catch { return $null }
}

function New-State {
    # Waiting: alerts FORGE doesn't have yet, also when they are gone from the screen.
    # Done: what FORGE took, by id and words, so nothing is sent twice.
    return @{ Waiting = [ordered]@{}; Done = @{}; AskedAt = [DateTime]::MinValue; HeardAt = [DateTime]::MinValue }
}

# One round. Alerts of chats that aren't ticked are kept in memory only while they are shown.
function Step-Alerts($state, [string]$url, [string]$token, [DateTime]$now) {
    $shown = @{}
    $new = $false
    foreach ($alert in @(Get-Alerts)) {
        $key = "$($alert.Id)|$($alert.At)|$($alert.Text)"
        $shown[$key] = $true
        if ($state.Done.ContainsKey($key) -or $state.Waiting.Contains($key)) { continue }
        $state.Waiting[$key] = @{ Alert = $alert; Refused = $false }
        $new = $true
    }
    foreach ($key in @($state.Waiting.Keys)) {
        if ($state.Waiting[$key].Refused -and -not $shown.ContainsKey($key)) { $state.Waiting.Remove($key) }
    }
    foreach ($key in @($state.Done.Keys)) {
        if (-not $shown.ContainsKey($key)) { $state.Done.Remove($key) }
    }
    while ($state.Waiting.Count -gt 500) { $state.Waiting.RemoveAt(0) }

    $askAgain = $state.Waiting.Count -and ($now - $state.AskedAt).TotalSeconds -ge $AskAgainSeconds
    $heartbeat = ($now - $state.HeardAt).TotalSeconds -ge $HeartbeatSeconds
    if (-not ($new -or $askAgain -or $heartbeat)) { return }
    $state.AskedAt = $now

    $keys = @($state.Waiting.Keys | Select-Object -Last 100)
    $titles = @(for ($i = 0; $i -lt $keys.Count; $i++) {
        $a = $state.Waiting[$keys[$i]].Alert
        @{ id = $i; title = $a.Title; at = $a.At }
    })
    $answer = Send-Alerts $url $token $titles
    if ($null -eq $answer) { return } # FORGE isn't running: they wait
    $state.HeardAt = $now
    $need = @($answer.need | Where-Object { $null -ne $_ })
    for ($i = 0; $i -lt $keys.Count; $i++) { $state.Waiting[$keys[$i]].Refused = $i -notin $need }
    if (-not $need.Count) { return }
    # In parts, because FORGE takes only so much at once.
    for ($from = 0; $from -lt $need.Count; $from += 10) {
        $part = @($need[$from..([Math]::Min($from + 9, $need.Count - 1))])
        $words = @($part | ForEach-Object {
            $a = $state.Waiting[$keys[$_]].Alert
            $text = $a.Text
            if ($text.Length -gt 5000) { $text = $text.Substring(0, 5000) }
            @{ id = $_; title = $a.Title; text = $text; at = $a.At }
        })
        if ($null -eq (Send-Alerts $url $token $words)) { return }
        foreach ($i in $part) {
            $state.Waiting.Remove($keys[$i])
            $state.Done[$keys[$i]] = $true
        }
    }
}

if ($TestMode) { return }

# One is enough. The name is this user's own.
$mutex = New-Object System.Threading.Mutex($false, "Local\forge-whatsapp-alerts")
try { if (-not $mutex.WaitOne(0)) { exit 0 } } catch [System.Threading.AbandonedMutexException] { }
try {
    if (-not (Connect-Listener)) { exit 2 }
    $state = New-State
    while ($true) {
        try {
            $secret = Get-FileSetting "AGENT_LINK_SECRET"
            if ($secret) { Step-Alerts $state (Get-Endpoint) (Get-Token $secret) ([DateTime]::UtcNow) }
        } catch { Start-Sleep -Seconds 5 } # nothing is logged: errors could hold words of an alert
        Start-Sleep -Seconds 1
    }
} finally {
    $mutex.ReleaseMutex()
}
