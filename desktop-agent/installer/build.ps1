# Builds artifacts\installer\WorkPulseAgent-<version>.exe. Needs the .NET 10 SDK and Inno Setup 6.
# With an address and a key, computers fetch later versions by themselves: see docs/WINDOWS_AGENT.md.
param(
    [string]$Version,
    # The folder on the web that installer/release.ps1 fills.
    [string]$UpdateAddress = $env:WORKPULSE_UPDATE_ADDRESS,
    # The public key, as Base64 without line breaks.
    [string]$UpdateKey = $env:WORKPULSE_UPDATE_KEY
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
if (-not $Version) { $Version = ([xml](Get-Content "$root\Directory.Build.props")).Project.PropertyGroup.Version }
if ([bool]$UpdateAddress -ne [bool]$UpdateKey) { throw 'Give both the address and the key for updates, or neither' }
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $compiler)) { throw 'Install Inno Setup 6 from https://jrsoftware.org/isdl.php' }

if (Test-Path "$root\artifacts") { Remove-Item -Recurse "$root\artifacts" }
dotnet publish "$root\src\WorkPulse.Agent.Windows" -c Release -r win-x64 --self-contained -o "$root\artifacts\publish" `
    "-p:Version=$Version" "-p:UpdateAddress=$UpdateAddress" "-p:UpdateKey=$UpdateKey"
if ($LASTEXITCODE) { throw 'dotnet publish failed' }
$options = @('/Qp', "/DAppVersion=$Version")
if ($UpdateAddress) { $options += '/DUpdates' }
& $compiler @options "$PSScriptRoot\workpulse.iss"
if ($LASTEXITCODE) { throw 'The installer did not compile' }
Get-ChildItem "$root\artifacts\installer"
