# Creates .env from .env.example with a random value for every empty entry.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root ".env"
if (Test-Path $target) {
    Write-Output ".env already exists. Nothing changed."
    exit 0
}
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$lines = Get-Content (Join-Path $root ".env.example") | ForEach-Object {
    if ($_ -cmatch "^[A-Z0-9_]+=$") {
        $bytes = New-Object byte[] 24
        $rng.GetBytes($bytes)
        $_ + (($bytes | ForEach-Object { $_.ToString("x2") }) -join "")
    } else {
        $_
    }
}
# Docker Compose needs UTF-8 without a byte order mark.
[System.IO.File]::WriteAllText($target, ($lines -join "`n") + "`n")
Write-Output "Created .env"
