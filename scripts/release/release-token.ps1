# Owner/agent setup of the machine release token.
#   release-token.ps1 -Rotate   create a new token, store it under DPAPI, put its SHA-256
#                               in the Worker secret RELEASE_TOKEN_HASH (production)
#   release-token.ps1 -Show     print only whether a token is stored (never the token)
# The token never leaves this machine except as a hash. It is not printed or logged.
param([switch]$Rotate, [switch]$Show)
$ErrorActionPreference = 'Stop'
$store = Join-Path $env:LOCALAPPDATA 'ORNG-LED-CONTROL\release'
$file = Join-Path $store 'release-token.dpapi'
if ($Show -or -not $Rotate) {
    if (Test-Path $file) { Write-Host "release token stored: $file" } else { Write-Host 'release token: not set' }
    exit 0
}
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = 'orng_rel_' + ([Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_'))
$sha = [Security.Cryptography.SHA256]::Create()
$hash = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($token)) | ForEach-Object { $_.ToString('x2') })
$cloud = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'cloud'
$wrapper = Join-Path $PSScriptRoot '..\cloudflare\cf-wrangler.ps1'
Push-Location $cloud
try {
    # Server side first: if it fails, the local token is not replaced.
    $hash | & powershell -NoProfile -ExecutionPolicy Bypass -File $wrapper secret put RELEASE_TOKEN_HASH --env production | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "wrangler secret put failed ($LASTEXITCODE)" }
} finally { Pop-Location }
New-Item -ItemType Directory -Force -Path $store | Out-Null
(ConvertTo-SecureString $token -AsPlainText -Force | ConvertFrom-SecureString) | Set-Content -Path $file -Encoding ascii
$token = $null
Write-Host "OK: RELEASE_TOKEN_HASH set in Cloudflare; token stored (DPAPI) at $file"
Write-Host "sha256 prefix: $($hash.Substring(0,8))"
