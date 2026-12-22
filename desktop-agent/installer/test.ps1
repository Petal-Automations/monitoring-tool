# Installs, starts, updates and removes the agent for real. Run it on a disposable Windows machine only.
$ErrorActionPreference = 'Stop'
$setup = (Get-ChildItem "$PSScriptRoot\..\artifacts\installer\*.exe").FullName
$program = "$env:ProgramFiles\WorkPulse\WorkPulseAgent.exe"
$run = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run'

function Assert($condition, $message) {
    if (-not $condition) { throw "FAILED: $message" }
    Write-Host "ok: $message"
}
function Invoke-Setup($file, $name) {
    $log = "$env:TEMP\$name.log"
    $process = Start-Process $file '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$log" -PassThru
    # Not "Start-Process -Wait": that also waits for the agent, which setup starts again after an update.
    $ended = $process.WaitForExit(120000)
    if (-not $ended -or $process.ExitCode) {
        Get-Content $log | Select-Object -Last 40
        throw "$name failed, exit code: $($process.ExitCode)"
    }
}
function Get-Agent { Get-Process WorkPulseAgent -ErrorAction SilentlyContinue }
function Wait-Until($condition, $seconds = 20) {
    for ($i = 0; $i -lt $seconds * 2; $i++) { if (& $condition) { return $true }; Start-Sleep -Milliseconds 500 }
    return $false
}

Invoke-Setup $setup 'install'
Assert (Test-Path $program) 'the program is installed'
Assert ((Get-ItemProperty $run).WorkPulse -eq "`"$program`" --startup") 'it starts at sign-in'
Assert (Test-Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\WorkPulse.lnk") 'it is in the Start menu'

Start-Process $program
Assert (Wait-Until { (Get-Agent).MainWindowTitle -eq 'WorkPulse' }) 'the agent opens its window'
Start-Process $program -Wait
Assert (@(Get-Agent).Count -eq 1) 'a second start does not run a second agent'
$log = Get-Content "$env:LOCALAPPDATA\WorkPulse\logs\*.log" -Raw
Assert ($log -match 'not linked, so nothing is recorded') 'the log says that nothing is recorded'
Assert (-not (Test-Path "$env:LOCALAPPDATA\WorkPulse\*.dat")) 'nothing is stored before linking'
# The message about a crash has the same title as the window, so only the log and the end tell them apart.
Assert ($log -notmatch 'crashed') 'the agent did not crash'
$started = Get-Agent
$asked = Start-Process $program '--quit' -PassThru -Wait
Assert ($asked.ExitCode -eq 0 -and $started.WaitForExit(1000)) 'the agent ends in order when asked'
Start-Process $program
Assert (Wait-Until { (Get-Agent).MainWindowTitle -eq 'WorkPulse' }) 'it starts again'

$before = (Get-Agent).Id
Invoke-Setup $setup 'update'
Assert (Wait-Until { (Get-Agent) -and (Get-Agent).Id -ne $before }) 'an update restarts the running agent'

Start-Sleep 3
$log = Get-Content "$env:LOCALAPPDATA\WorkPulse\logs\*.log" -Raw
Assert ($log -notmatch 'crashed' -and (Get-Agent)) 'the restarted agent works'

Invoke-Setup "$env:ProgramFiles\WorkPulse\unins000.exe" 'uninstall'
Assert (Wait-Until { -not (Get-Agent) -and -not (Test-Path $program) }) 'removing it stops and deletes the agent'
Assert (-not (Get-ItemProperty $run).WorkPulse) 'the startup entry is gone'
