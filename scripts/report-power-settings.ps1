# READ-ONLY report of Windows power settings relevant to lid-closed operation. Never changes anything.
# Run in Windows PowerShell:  powershell -File scripts\report-power-settings.ps1
$ErrorActionPreference = 'Stop'
$lid = '5ca83367-6e45-459f-a27b-476b1d01c936'   # lid close action; 0 do nothing, 1 sleep, 2 hibernate, 3 shut down
$labels = @{ 0 = 'Do nothing'; 1 = 'Sleep'; 2 = 'Hibernate'; 3 = 'Shut down' }
Write-Output '== Active scheme =='
& powercfg.exe /getactivescheme
Write-Output '== Lid close action (SUB_BUTTONS) =='
& powercfg.exe /q SCHEME_CURRENT SUB_BUTTONS $lid
$text = & powercfg.exe /q SCHEME_CURRENT SUB_BUTTONS $lid | Out-String
foreach ($kind in 'AC', 'DC') {
    if ($text -match "Current $kind Power Setting Index: 0x([0-9a-fA-F]+)") {
        $v = [Convert]::ToInt32($Matches[1], 16)
        $name = $labels[$v]
        $verdict = if ($v -eq 0) { 'OK for lid-closed operation' } else { 'WILL NOT keep running with the lid closed' }
        Write-Output ("Lid close on {0}: {1} -> {2}" -f $kind, $name, $verdict)
    }
}
Write-Output '== Sleep and hibernate timeouts (SUB_SLEEP) =='
& powercfg.exe /q SCHEME_CURRENT SUB_SLEEP
Write-Output '== Available sleep states =='
& powercfg.exe /a
Write-Output 'Report only. See docs/OPS_MAINTENANCE.md for the owner-applied settings.'
