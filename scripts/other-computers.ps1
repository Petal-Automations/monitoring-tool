# Lets other computers connect to the WorkPulse on this one, for a test with test data.
#
#   powershell -ExecutionPolicy Bypass -File scripts\other-computers.ps1          opens the connection
#   powershell -ExecutionPolicy Bypass -File scripts\other-computers.ps1 -Stop    closes it
#
# It starts WorkPulse with a temporary https address of Cloudflare, which leads only to what the
# Windows agent needs. The web application and its sign-in stay on this computer.
param([switch]$Stop)

# Docker writes its progress to the error stream, which is no error. Exit codes are checked instead.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
$files = @("-f", "compose.yaml", "-f", "compose.agents.yaml")

function Assert-Done([string]$what) {
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`n$what" -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path ".env")) {
    Write-Host "There is no .env file in this folder. Copy it from the folder that you used before, or run scripts\setup-env.ps1 if this is your first time." -ForegroundColor Red
    exit 1
}
docker version --format "Docker {{.Server.Version}}"
Assert-Done "Docker does not answer. Start Docker Desktop, wait until it says that it is running, and try again."

if ($Stop) {
    $env:WP_AGENT_URL = ""
    docker compose @files rm --stop --force tunnel agent-gateway
    Assert-Done "The connection could not be closed. Quit Docker Desktop to close it."
    docker compose up -d --wait
    Assert-Done "The connection is closed, but WorkPulse did not start again. The lines above say why."
    Write-Host "`nClosed. Other computers can no longer connect. WorkPulse still runs at http://localhost:8080 on this computer."
    exit 0
}

# An address belongs to one start of the tunnel. Keep the one that runs, so that linked computers stay linked.
$running = docker compose @files ps --quiet --status running tunnel
if (-not $running) {
    $env:WP_AGENT_URL = ""
    docker compose @files rm --stop --force tunnel
}
docker compose @files build
Assert-Done "WorkPulse could not be built. The lines above say why."
docker compose @files up -d --wait tunnel
Assert-Done "No connection to Cloudflare. Check the internet connection and whether a firewall blocks it, then try again."
$answer = docker compose @files exec -T agent-gateway wget -q -O - http://tunnel:20241/quicktunnel
$name = "$answer" -replace '^.*"hostname":\s*"([^"]*)".*$', '$1'
if ($name -notmatch '^[a-z0-9-]+\.trycloudflare\.com$') {
    Write-Host "`nCloudflare gave no address. Run this again with -Stop, and then without." -ForegroundColor Red
    exit 1
}
$env:WP_AGENT_URL = "https://$name"
docker compose @files up -d --wait
Assert-Done "WorkPulse did not start. The lines above say why."

# A new address needs a moment until every name server knows it.
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$works = $false
foreach ($try in 1..12) {
    Start-Sleep -Seconds 5
    try {
        $page = Invoke-WebRequest -Uri "https://$name/" -UseBasicParsing -TimeoutSec 10
        if ($page.StatusCode -eq 200) { $works = $true; break }
    } catch {
        Write-Host "Waiting for https://$name ..."
    }
}
if (-not $works) {
    Write-Host "`nThe address does not answer on this computer yet. Open https://$name in a browser on the other computer. If it shows a line about WorkPulse, go on. If not, run this again with -Stop, and then without." -ForegroundColor Yellow
    exit 1
}
Write-Host "`nReady. Other computers can connect now, through https://$name" -ForegroundColor Green
Write-Host "1. Open http://localhost:8080 on this computer, then Computers, Link a computer, and choose the employee."
Write-Host "2. Install the WorkPulse program on the other computer, and paste the link there."
Write-Host "Keep this computer on and Docker running. After a restart, run this again and link the other computer again."
Write-Host "To close the connection: powershell -ExecutionPolicy Bypass -File scripts\other-computers.ps1 -Stop"
