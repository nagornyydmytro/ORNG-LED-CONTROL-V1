# ORNG-LED-CONTROL Cloudflare auth library (dot-source). Windows PowerShell 5.1+.
# The API token lives only in a per-user DPAPI-encrypted file (or the project-specific CI env var
# ORNG_CLOUDFLARE_API_TOKEN). It is never written to git, logs, argv or global environment.
Set-StrictMode -Version Latest
$script:CfDir = Split-Path -Parent $PSCommandPath
$script:CfProject = Get-Content (Join-Path $script:CfDir 'project.json') -Raw | ConvertFrom-Json
$script:CfStore = Join-Path $env:LOCALAPPDATA $script:CfProject.storeDir
$script:CfTokenFile = Join-Path $script:CfStore 'api-token.dpapi'
$script:CfStatusFile = Join-Path $script:CfStore 'auth-status.json'

function Get-OrngCfToken {
    $ci = [Environment]::GetEnvironmentVariable($script:CfProject.tokenEnvVar)
    if ($ci) { return $ci.Trim() }
    if (-not (Test-Path $script:CfTokenFile)) { return $null }
    $sec = (Get-Content $script:CfTokenFile -Raw).Trim() | ConvertTo-SecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Save-OrngCfToken([securestring]$Secret) {
    New-Item -ItemType Directory -Force $script:CfStore | Out-Null
    ($Secret | ConvertFrom-SecureString) | Set-Content -Path $script:CfTokenFile -Encoding ascii
}

function Invoke-OrngCfApi([string]$Token, [string]$Path) {
    try {
        $r = Invoke-RestMethod -Uri "https://api.cloudflare.com/client/v4$Path" -Headers @{ Authorization = "Bearer $Token" } -TimeoutSec 20
        return @{ ok = [bool]$r.success; http = 200; body = $r }
    } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        return @{ ok = $false; http = $code; body = $null }
    }
}

# Returns @{ state = ok|no_token|invalid|wrong_account|transient; detail = '...' }  (never includes the secret)
function Test-OrngCfAuth {
    $acc = $script:CfProject.accountId
    $token = Get-OrngCfToken
    if (-not $token) { return @{ state = 'no_token'; detail = 'No stored API token. Run scripts/cloudflare/cf-set-token.ps1.' } }

    $v = Invoke-OrngCfApi $token '/user/tokens/verify'
    if (-not $v.ok) { $v = Invoke-OrngCfApi $token "/accounts/$acc/tokens/verify" }
    if (-not $v.ok) {
        if ($v.http -eq 0 -or $v.http -ge 500) { return @{ state = 'transient'; detail = "Cloudflare API unreachable (HTTP $($v.http))." } }
        return @{ state = 'invalid'; detail = "Token rejected by Cloudflare (HTTP $($v.http)): revoked, expired or malformed." }
    }
    if ($v.body.result.status -ne 'active') { return @{ state = 'invalid'; detail = "Token status is '$($v.body.result.status)'." } }

    $a = Invoke-OrngCfApi $token '/accounts?per_page=50'
    if (-not $a.ok) {
        if ($a.http -eq 0 -or $a.http -ge 500) { return @{ state = 'transient'; detail = "Cloudflare API unreachable (HTTP $($a.http))." } }
        return @{ state = 'invalid'; detail = "Token cannot list its account (HTTP $($a.http)); add 'Account > Account Settings > Read'." }
    }
    $ids = @($a.body.result | ForEach-Object { $_.id })
    if ($ids -notcontains $acc) { return @{ state = 'wrong_account'; detail = "Token does not belong to expected account $acc." } }
    $others = @($ids | Where-Object { $_ -ne $acc })
    if ($others.Count -gt 0) { return @{ state = 'wrong_account'; detail = "Token can also reach $($others.Count) other account(s); isolation requires an account-scoped token for $acc only." } }

    $detail = "Token active, scoped to $acc only."
    $exp = $v.body.result.PSObject.Properties['expires_on']
    if ($exp -and $exp.Value) {
        $days = ([datetime]$exp.Value - (Get-Date)).TotalDays
        $detail += " Expires $($exp.Value)."
        if ($days -lt $script:CfProject.minDaysBeforeExpiryWarning) { return @{ state = 'expiring'; detail = $detail } }
    }
    return @{ state = 'ok'; detail = $detail }
}

function Test-OrngCfConfigAccount([string]$ConfigPath) {
    if (-not (Test-Path $ConfigPath)) { return $true }
    $ids = [regex]::Matches((Get-Content $ConfigPath -Raw), '"account_id"\s*:\s*"([0-9a-f]{32})"') | ForEach-Object { $_.Groups[1].Value }
    foreach ($i in $ids) { if ($i -ne $script:CfProject.accountId) { return $false } }
    return $true
}

function Write-OrngCfStatus($Result) {
    New-Item -ItemType Directory -Force $script:CfStore | Out-Null
    @{ state = $Result.state; detail = $Result.detail; checkedAt = (Get-Date).ToString('o') } | ConvertTo-Json | Set-Content $script:CfStatusFile -Encoding utf8
}
