# Owner-run: paste the API token (hidden input) and press Enter. Validates before saving.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'cf-auth.ps1')
Write-Host "ORNG-LED-CONTROL Cloudflare API token (account $($script:CfProject.accountId))" -ForegroundColor Cyan
Write-Host "Required permissions (Account-scoped, this account only):"
$script:CfProject.requiredPermissions | ForEach-Object { Write-Host "  - $_" }
$sec = Read-Host -AsSecureString 'Paste token (hidden), then Enter'
if ($sec.Length -eq 0) { Write-Host 'Empty input, nothing saved.' -ForegroundColor Yellow; Read-Host 'Enter to close'; exit 1 }
$old = if (Test-Path $script:CfTokenFile) { (Get-Content $script:CfTokenFile -Raw).Trim() } else { $null }
Save-OrngCfToken $sec
$r = Test-OrngCfAuth
Write-OrngCfStatus $r
if ($r.state -in 'ok', 'expiring') { Write-Host "OK: $($r.detail)" -ForegroundColor Green }
else {
    if ($old) { $old | Set-Content $script:CfTokenFile -Encoding ascii } else { Remove-Item $script:CfTokenFile -Force }
    Write-Host "REJECTED ($($r.state)): $($r.detail). Previous state restored." -ForegroundColor Red
}
Read-Host 'Enter to close'
