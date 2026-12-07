param(
    [string]$ChatId = "7787491984",
    [string]$Timezone = "Asia/Manila"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$PyExe = Join-Path $ProjectRoot "backend\.venv\Scripts\python.exe"

# Ensure Hermes CLI and System32 are on PATH even in stripped IDE terminals
$HermesBin = Join-Path $env:LOCALAPPDATA "hermes\bin"
if (Test-Path $HermesBin) {
    $env:Path = "$HermesBin;C:\Windows\System32\WindowsPowerShell\v1.0;C:\Windows\System32;$env:Path"
}

if (-not (Get-Command hermes -ErrorAction SilentlyContinue)) {
    throw "hermes CLI not found. Install Hermes Agent first."
}

# 1. Sync profiles & shim scripts first
& (Join-Path $ProjectRoot "install_hermes_profiles.ps1")

# 2. Resolve profile cron/jobs.json to avoid duplicate job creation on re-runs
$HermesProfiles = Join-Path $env:LOCALAPPDATA "hermes\profiles"
if (-not (Test-Path $HermesProfiles)) {
    $HermesProfiles = Join-Path $env:USERPROFILE ".hermes\profiles"
}
$JobsJsonPath = Join-Path $HermesProfiles "freight-automation\cron\jobs.json"
$ExistingNames = @{}
if (Test-Path $JobsJsonPath) {
    try {
        $Parsed = Get-Content -Path $JobsJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($j in ($Parsed.jobs)) {
            if ($j.name) { $ExistingNames[$j.name] = $true }
        }
    } catch {}
}

$TgTarget = if ($ChatId) { "telegram:$ChatId" } else { "telegram" }

$Jobs = @(
    @{ Name = "freight-morning-harvest";   Schedule = "0 9,14 * * *";     Script = "freight_fb_harvest_job.py";      Deliver = $TgTarget }
    @{ Name = "freight-fb-autochat";       Schedule = "0 11,15 * * *";    Script = "freight_fb_autochat_job.py";     Deliver = $TgTarget }
    @{ Name = "freight-messenger-watcher"; Schedule = "*/5 9-20 * * *";   Script = "freight_watcher_job.py";         Deliver = "local"   }
    @{ Name = "freight-fb-organic";        Schedule = "15 10,13,16 * * *";Script = "freight_organic_job.py";         Deliver = "local"   }
    @{ Name = "freight-alibaba-harvest";   Schedule = "33 9,14 * * *";    Script = "freight_alibaba_harvest_job.py"; Deliver = $TgTarget }
    @{ Name = "freight-alibaba-autochat";  Schedule = "33 10,13,16 * * *";Script = "freight_alibaba_autochat_job.py";Deliver = $TgTarget }
    @{ Name = "freight-alibaba-watcher";   Schedule = "*/5 9-20 * * *";   Script = "freight_alibaba_watcher_job.py"; Deliver = $TgTarget }
    @{ Name = "freight-daily-learning";    Schedule = "0 18 * * *";       Script = "freight_daily_learning_job.py";  Deliver = "local"   }
    @{ Name = "freight-health-watchdog";   Schedule = "*/15 * * * *";     Script = "freight_watchdog.py";            Deliver = $TgTarget }
)

Write-Host ""
Write-Host "Registering 9 Hermes --no-agent autopilot cron jobs for 'freight-automation'..." -ForegroundColor Cyan

foreach ($job in $Jobs) {
    if ($ExistingNames.ContainsKey($job.Name)) {
        Write-Host "  [SKIP] $($job.Name) already exists." -ForegroundColor Yellow
        continue
    }
    Write-Host "  [ADD]  $($job.Name) ($($job.Schedule))" -ForegroundColor Green
    & hermes -p freight-automation cron create $job.Schedule `
        --name $job.Name `
        --no-agent `
        --script $job.Script `
        --interpreter $PyExe `
        --workdir $ProjectRoot `
        --timezone $Timezone `
        --catch-up off `
        --no-wrap-response `
        --deliver $job.Deliver `
        --failure-deliver $TgTarget
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create cron job '$($job.Name)' (exit $LASTEXITCODE)."
    }
}

Write-Host ""
Write-Host "Current Hermes cron schedule for 'freight-automation':" -ForegroundColor Cyan
& hermes -p freight-automation cron list
