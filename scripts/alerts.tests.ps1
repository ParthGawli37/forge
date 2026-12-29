# Tests for alerts.ps1 without Windows or FORGE: pwsh -File scripts/alerts.tests.ps1
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "alerts.ps1") -TestMode

$script:Shown = @()
$script:Sent = @()
$script:Need = @()
$script:Running = $true
function Get-Alerts { $script:Shown }
function Test-PhoneLink { $true }
function Invoke-RestMethod($Method, $Uri, $Headers, $TimeoutSec, $ContentType, $Body) {
    if (-not $script:Running) { throw "not running" }
    $read = [Text.Encoding]::UTF8.GetString($Body) | ConvertFrom-Json
    $script:Sent += , $read
    $first = $read.alerts.Count -and -not $read.alerts[0].text
    [pscustomobject]@{ on = $true; need = if ($first) { @($read.alerts | Where-Object { $_.title -in $script:Need } | ForEach-Object { $_.id }) } else { @() } }
}
function Alert($id, $title, $text) { [pscustomobject]@{ Id = $id; At = "2026-12-29T11:00:00+05:30"; Title = $title; Text = $text } }
function Same($got, $want, $what) { if ("$got" -ne "$want") { throw "${what}: got '$got', want '$want'" } }

$state = New-State
$now = [DateTime]::UtcNow
$step = { param($s) Step-Alerts $state "http://x" "t" $now.AddSeconds($s) }

& $step 0
Same $script:Sent.Count 1 "a heartbeat at the start"
Same ($script:Sent[0].alerts -is [array]) $true "no alerts are an empty list"

$script:Shown = @((Alert 1 "Family: Ravi" "private"), (Alert 2 "QA Group: Asha" "check this"))
$script:Need = @("QA Group: Asha")
& $step 1
Same $script:Sent.Count 3 "titles, then the words that were asked for"
Same ($script:Sent[1] | ConvertTo-Json -Depth 4).Contains("private") $false "words before they are asked for"
Same $script:Sent[2].alerts.Count 1 "only the ticked chat"
Same $script:Sent[2].alerts[0].title "QA Group: Asha" "the ticked chat"
& $step 2
Same $script:Sent.Count 3 "nothing new"

$script:Need = @("QA Group: Asha", "Family: Ravi")
& $step 30
Same $script:Sent[-1].alerts[0].text "private" "a chat that was ticked meanwhile"

$script:Running = $false
$script:Shown = @(Alert 3 "QA Group: Asha" "while FORGE is off")
& $step 40
$script:Shown = @()
& $step 41
$script:Running = $true
& $step 70
Same $script:Sent[-1].alerts[0].text "while FORGE is off" "an alert that was gone before FORGE ran"
Same $state.Waiting.Count 0 "nothing waits"

Same (Get-Token "s") "fdd6d11366d0c45ff9b9e45201e85df0029b7214705f81992cb9d5dd06396d13" "the token FORGE expects"
"All alert tests passed."
