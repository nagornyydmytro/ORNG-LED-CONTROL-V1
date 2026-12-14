# Auth diagnostics. Exit 0 = usable. Notifies the owner (balloon, max 1/day) ONLY for no_token/invalid/wrong_account.
param([switch]$Quiet, [switch]$Notify)
. (Join-Path $PSScriptRoot 'cf-auth.ps1')
$r = Test-OrngCfAuth
Write-OrngCfStatus $r
if (-not $Quiet) { Write-Host "[$($r.state)] $($r.detail)" }
if ($Notify -and $r.state -in 'no_token', 'invalid', 'wrong_account', 'expiring') {
    $flag = Join-Path $script:CfStore 'last-notified.txt'
    $recent = (Test-Path $flag) -and ((Get-Date) - (Get-Item $flag).LastWriteTime).TotalHours -lt 24
    if (-not $recent) {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Warning; $n.Visible = $true
        $n.ShowBalloonTip(15000, 'ORNG LED: Cloudflare token', "$($r.state): replace it with scripts\cloudflare\cf-set-token.ps1", 'Warning')
        Start-Sleep 16; $n.Dispose()
        Set-Content $flag (Get-Date).ToString('o')
    }
}
exit $(if ($r.state -in 'ok', 'expiring', 'transient') { 0 } else { 1 })
