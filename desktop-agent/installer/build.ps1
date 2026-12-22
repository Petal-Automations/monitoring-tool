# Builds artifacts\installer\WorkPulseAgent-<version>.exe. Needs the .NET 10 SDK and Inno Setup 6.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$version = ([xml](Get-Content "$root\Directory.Build.props")).Project.PropertyGroup.Version
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $compiler)) { throw 'Install Inno Setup 6 from https://jrsoftware.org/isdl.php' }

if (Test-Path "$root\artifacts") { Remove-Item -Recurse "$root\artifacts" }
dotnet publish "$root\src\WorkPulse.Agent.Windows" -c Release -r win-x64 --self-contained -o "$root\artifacts\publish"
if ($LASTEXITCODE) { throw 'dotnet publish failed' }
& $compiler /Qp "/DAppVersion=$version" "$PSScriptRoot\workpulse.iss"
if ($LASTEXITCODE) { throw 'The installer did not compile' }
Get-ChildItem "$root\artifacts\installer"
