param(
    [Parameter(Mandatory=$true)][string]$BotToken,
    [Parameter(Mandatory=$true)][string]$ChatId
)

$ErrorActionPreference = "Stop"
$env:NO_PROXY = "127.0.0.1,localhost"

# 1. Save into FreightAgent PH settings (enables instant Step-4 completion alerts & Excel digest)
$body = @{
    telegram_enabled = $true
    telegram_bot_token = $BotToken
    telegram_chat_id = $ChatId
} | ConvertTo-Json

Invoke-RestMethod -Method Patch -Uri "http://127.0.0.1:8000/api/settings" -ContentType "application/json" -Body $body | Out-Null
Write-Host "[1/3] Saved Telegram credentials to FreightAgent PH (:8000)." -ForegroundColor Green

# 2. Save into Hermes freight-automation profile .env for 2-way Telegram Boss Bot
$EnvFile = Join-Path $env:LOCALAPPDATA "hermes\profiles\freight-automation\.env"
$lines = if (Test-Path $EnvFile) { Get-Content $EnvFile } else { @() }
$lines = $lines | Where-Object { $_ -notmatch '^(TELEGRAM_BOT_TOKEN|TELEGRAM_ALLOWED_USERS|TELEGRAM_HOME_CHANNEL)=' }
$lines += "TELEGRAM_BOT_TOKEN=$BotToken"
$lines += "TELEGRAM_ALLOWED_USERS=$ChatId"
$lines += "TELEGRAM_HOME_CHANNEL=$ChatId"
Set-Content -Path $EnvFile -Value $lines -Encoding UTF8
Write-Host "[2/3] Connected Hermes 'freight-automation' profile to Telegram." -ForegroundColor Green

# 3. Send immediate Excel Boss Digest test to verify Telegram delivery
$res = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/export/telegram-digest" -TimeoutSec 30
if ($res.ok) {
    Write-Host "[3/3] SUCCESS! Sent live Excel comparison digest to your Telegram!" -ForegroundColor Cyan
} else {
    Write-Host "[3/3] Warning: Telegram test returned: $($res.detail | ConvertTo-Json -Compress)" -ForegroundColor Yellow
}
