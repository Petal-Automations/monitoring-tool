# Offers an installer to all computers: writes latest.json and latest.json.sig next to it.
# Needs PowerShell 7. Upload the installer first, then latest.json.sig, and latest.json last.
param(
    [Parameter(Mandatory)][string]$Installer,
    # The address where the installer can be fetched.
    [Parameter(Mandatory)][uri]$Address,
    # The private key as a PEM file. Whoever has it can run programs on every computer with the agent.
    [Parameter(Mandatory)][string]$Key,
    [Version]$Version
)
$ErrorActionPreference = 'Stop'
$file = Get-Item $Installer
if (-not $Version) { $Version = [Version]($file.BaseName -replace '^WorkPulseAgent-', '') }
$offer = [ordered]@{
    version = "$Version"
    address = $Address.AbsoluteUri
    sha256  = (Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant()
    size    = $file.Length
}
$bytes = [Text.UTF8Encoding]::new($false).GetBytes(($offer | ConvertTo-Json))
$signer = [Security.Cryptography.ECDsa]::Create()
$signer.ImportFromPem((Get-Content $Key -Raw))
$signature = $signer.SignData(
    $bytes, [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.DSASignatureFormat]::Rfc3279DerSequence)
[IO.File]::WriteAllBytes((Join-Path $file.DirectoryName 'latest.json.sig'), $signature)
[IO.File]::WriteAllBytes((Join-Path $file.DirectoryName 'latest.json'), $bytes)
$offer
