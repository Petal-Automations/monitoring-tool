# Builds three versions with a key that exists only here, and lets the installed agent update itself.
# Run it on a disposable Windows machine only. Needs PowerShell 7 and Python for a small web server.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$program = "$env:ProgramFiles\WorkPulse\WorkPulseAgent.exe"
$log = "$env:ProgramFiles\WorkPulse Updates\updates.log"
$site = New-Item -ItemType Directory (Join-Path $env:TEMP "updates-$(Get-Random)")
$address = 'http://127.0.0.1:8099/'

function Assert($condition, $message) {
    if (-not $condition) {
        if (Test-Path $log) { Get-Content $log }
        Get-Content "$env:ProgramFiles\WorkPulse Updates\setup.log" -ErrorAction SilentlyContinue | Select-Object -Last 40
        throw "FAILED: $message"
    }
    Write-Host "ok: $message"
}
function Get-Installed { (Get-Item $program).VersionInfo.ProductVersion }
function Get-Agent { Get-Process WorkPulseAgent -ErrorAction SilentlyContinue }
function New-Key($name) {
    $key = [Security.Cryptography.ECDsa]::Create([Security.Cryptography.ECCurve+NamedCurves]::nistP256)
    Set-Content "$site\..\$name.pem" $key.ExportPkcs8PrivateKeyPem()
    $key
}
function New-Installer($version) {
    & "$PSScriptRoot\build.ps1" -Version $version -UpdateAddress $address -UpdateKey $public | Out-Host
    Copy-Item "$root\artifacts\installer\WorkPulseAgent-$version.exe" $site
}
function New-Offer($version, $key = 'maker') {
    & "$PSScriptRoot\release.ps1" -Installer "$site\WorkPulseAgent-$version.exe" `
        -Address "${address}WorkPulseAgent-$version.exe" -Key "$site\..\$key.pem" | Out-Host
}
function Invoke-UpdateTask($expected) {
    $before = if (Test-Path $log) { (Get-Content $log).Count } else { 0 }
    schtasks /Run /TN 'WorkPulse\Update' | Out-Null
    for ($i = 0; $i -lt 180; $i++) {
        Start-Sleep 1
        if ((Test-Path $log) -and ((Get-Content $log | Select-Object -Skip $before) -match $expected)) { Start-Sleep 3; return $true }
    }
    return $false
}

$public = [Convert]::ToBase64String((New-Key 'maker').ExportSubjectPublicKeyInfo())
New-Key 'stranger' | Out-Null
$server = Start-Process python '-m', 'http.server', '8099', '--bind', '127.0.0.1', '--directory', $site -PassThru -WindowStyle Hidden
try {
    New-Installer '0.90.2'
    # A version with a damaged part. The installer works, and the program does not.
    Set-Content "$root\artifacts\publish\WorkPulse.Agent.Core.dll" 'damaged'
    & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Qp /DAppVersion=0.90.3 /DUpdates "$PSScriptRoot\workpulse.iss"
    if ($LASTEXITCODE) { throw 'The installer did not compile' }
    Copy-Item "$root\artifacts\installer\WorkPulseAgent-0.90.3.exe" $site
    New-Installer '0.90.1'

    Start-Process "$site\WorkPulseAgent-0.90.1.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
    Assert ((Get-Installed) -eq '0.90.1') 'the first version is installed'
    $task = Get-ScheduledTask -TaskPath '\WorkPulse\' -TaskName 'Update'
    Assert ($task.Principal.UserId -eq 'SYSTEM') 'Windows looks for updates by itself'

    New-Offer '0.90.2' 'stranger'
    Assert (Invoke-UpdateTask 'not signed by the maker') 'an update that somebody else signed is refused'
    Assert ((Get-Installed) -eq '0.90.1') 'nothing changed'

    New-Offer '0.90.2'
    Start-Process $program
    for ($i = 0; $i -lt 40 -and (Get-Agent).MainWindowTitle -ne 'WorkPulse'; $i++) { Start-Sleep -Milliseconds 500 }
    $running = (Get-Agent).Id
    Assert (Invoke-UpdateTask 'waits until nobody is signed in') 'an update waits while the agent runs'
    Assert ((Get-Agent).Id -eq $running -and (Get-Installed) -eq '0.90.1') 'the running agent was left alone'
    Start-Process $program '--quit' -Wait

    # As after a start of the computer without a network: the installer is here already.
    Rename-Item "$site\latest.json" 'away.json'
    Assert (Invoke-UpdateTask 'Version \{Version\} is installed') 'the update that waited is installed without a network'
    Assert ((Get-Installed) -eq '0.90.2') 'the new version is there'
    Get-Agent | Stop-Process -Force

    New-Offer '0.90.3'
    Assert (Invoke-UpdateTask 'does not work') 'a broken version is noticed'
    Assert ((Get-Installed) -eq '0.90.2' -and (Get-Item "$env:ProgramFiles\WorkPulse\WorkPulse.Agent.Core.dll").Length -gt 10000) 'the version before it is back'
    Get-Agent | Stop-Process -Force
    Assert (Invoke-UpdateTask 'did not work on this computer') 'the broken version is not tried again'

    Start-Process "$env:ProgramFiles\WorkPulse\unins000.exe" '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait
    for ($i = 0; $i -lt 40 -and (Test-Path $program); $i++) { Start-Sleep -Milliseconds 500 }
    Assert (-not (Test-Path "$env:ProgramFiles\WorkPulse Updates") -and
        -not (Get-ScheduledTask -TaskPath '\WorkPulse\' -ErrorAction SilentlyContinue)) 'removing the agent removes its tasks and updates'
}
finally {
    Stop-Process $server -Force
    Remove-Item -Recurse -Force $site, "$site\..\maker.pem", "$site\..\stranger.pem"
}
