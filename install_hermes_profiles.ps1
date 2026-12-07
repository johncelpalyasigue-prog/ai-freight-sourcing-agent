$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceDir = Join-Path $ProjectRoot "hermes-profiles"

# Resolve Hermes profiles root (matches MANIFEST.txt Windows path)
$HermesProfiles = Join-Path $env:LOCALAPPDATA "hermes\profiles"
if (-not (Test-Path $HermesProfiles)) {
    $AltProfiles = Join-Path $env:USERPROFILE ".hermes\profiles"
    if (Test-Path $AltProfiles) {
        $HermesProfiles = $AltProfiles
    } else {
        New-Item -ItemType Directory -Force -Path $HermesProfiles | Out-Null
    }
}

Write-Host "Installing Freight Automation Hermes profiles into: $HermesProfiles" -ForegroundColor Cyan

foreach ($ProfileName in @("freight-automation", "freight-facebook-main-agent")) {
    $Src = Join-Path $SourceDir $ProfileName
    $Dst = Join-Path $HermesProfiles $ProfileName
    if (Test-Path $Dst) {
        Write-Host "  [UPDATE] Updating existing profile: $ProfileName (preserving any existing .env/state.db)" -ForegroundColor Yellow
    } else {
        Write-Host "  [NEW]    Creating profile: $ProfileName" -ForegroundColor Green
        New-Item -ItemType Directory -Force -Path $Dst | Out-Null
    }
    Copy-Item -Path (Join-Path $Src "*") -Destination $Dst -Recurse -Force
    # Keep freight-automation laser-focused (prevent Hermes from seeding 50+ unrelated bundled skills)
    $Marker = Join-Path $Dst ".no-bundled-skills"
    if (-not (Test-Path $Marker)) { New-Item -ItemType File -Force -Path $Marker | Out-Null }
}

# Ensure global Hermes scripts dir also receives shim scripts (--script lookup compatibility)
$HermesRoot = Split-Path -Parent $HermesProfiles
$RootScripts = Join-Path $HermesRoot "scripts"
New-Item -ItemType Directory -Force -Path $RootScripts | Out-Null
$ProfileScripts = Join-Path $SourceDir "freight-automation\scripts"
if (Test-Path $ProfileScripts) {
    Copy-Item -Path (Join-Path $ProfileScripts "*") -Destination $RootScripts -Recurse -Force
}

# Ensure handoffs & task directories exist
New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "docs\handoffs") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "data\fb_subagent_tasks") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "data\fb_subagent_reports") | Out-Null

Write-Host ""
Write-Host "Done! Installed profiles (your existing hr-* profiles were NOT touched):" -ForegroundColor Green
Write-Host "  1. freight-automation           (Supervisor - chat here or connect to Telegram)"
Write-Host "  2. freight-facebook-main-agent  (Persistent FB Group Airfreight/LCL/FCL coordinator)"
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Start the FreightAgent PH backend:  .\start.bat"
Write-Host "  2. Set your LLM API key in the new profile (or copy your Anthropic/OpenAI key):"
Write-Host "       hermes -p freight-automation setup model"
Write-Host "       hermes -p freight-facebook-main-agent setup model"
Write-Host "  3. Launch Supervisor in Hermes:"
Write-Host "       hermes -p freight-automation"
Write-Host "     Or run a safe Dry-Run Facebook Airfreight Group discovery test:"
Write-Host "       hermes -p freight-facebook-main-agent"
