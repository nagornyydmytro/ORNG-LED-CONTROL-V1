# Project-isolated wrangler wrapper. Usage: cf-wrangler.ps1 <wrangler args...>  (run with cwd = cloud/)
# Injects CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID into THIS process only, after verifying the token.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'cf-auth.ps1')
$cloud = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'cloud'
Set-Location $cloud
$wargs = @($args)

if ($wargs -match '^--(account-id|profile)') { Write-Error 'Blocked: --account-id/--profile overrides are not allowed in this project.'; exit 2 }
if (-not (Test-OrngCfConfigAccount (Join-Path $cloud 'wrangler.jsonc'))) { Write-Error 'Blocked: wrangler.jsonc account_id differs from the project account.'; exit 2 }

$local = ($wargs.Count -eq 0) -or ($wargs[0] -in 'dev', 'types', '--version', '-v', '--help', '-h') -or ($wargs -contains '--local') -or ($wargs -contains '--dry-run')
if (-not $local) {
    $r = Test-OrngCfAuth
    Write-OrngCfStatus $r
    if ($r.state -notin 'ok', 'expiring') { Write-Error "Blocked ($($r.state)): $($r.detail)"; exit 3 }
    $env:CLOUDFLARE_API_TOKEN = Get-OrngCfToken
    $env:CLOUDFLARE_ACCOUNT_ID = $script:CfProject.accountId
}
& npx wrangler @wargs
exit $LASTEXITCODE
