# Registers a per-user scheduled task (no admin) running cf-doctor at logon and every 12h.
$doc = Join-Path $PSScriptRoot 'cf-doctor.ps1'
$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$doc`" -Quiet -Notify"
$trg = @((New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME), (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Hours 12)))
Register-ScheduledTask -TaskName 'ORNG-LED-CONTROL Cloudflare auth doctor' -Action $act -Trigger $trg -Force -Description 'Checks the project Cloudflare API token; notifies only if it needs replacing.' | Out-Null
Write-Host 'Doctor task registered.'
