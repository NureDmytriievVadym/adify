param(
    [Parameter(Mandatory)][string]$Project,
    [Parameter(Mandatory)][string]$Origin,
    [Parameter(Mandatory)][string]$Ca,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$Python,
    [switch]$R2Enabled,
    [ValidateRange(15, 60)][int]$R2Interval = 60
)

$ErrorActionPreference = 'Stop'
if ($Project -notmatch '^[a-z0-9][a-z0-9_-]*$' -or
    $Origin -notmatch '^https://(?:localhost|127\.0\.0\.1)(?::[0-9]+)?$') {
    throw 'Use the existing Compose project and its local HTTPS origin.'
}

$collector = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'supervise.py')).Path
$launcher = (Resolve-Path -LiteralPath $Python).Path
$basePython = & $launcher -c 'import sys; print(sys._base_executable)'
if ($LASTEXITCODE -or !$basePython) { throw 'Could not locate the base Python installation.' }
$pythonExe = (Resolve-Path -LiteralPath (Join-Path (Split-Path $basePython) 'pythonw.exe')).Path
$caFile = (Resolve-Path -LiteralPath $Ca).Path
$outputPath = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$name = "Adify Collector ($Project)"
$arguments = "`"$collector`" --project $Project --origin $Origin --ca `"$caFile`" --output `"$outputPath`""
if ($R2Enabled) {
    $arguments += " --r2-enabled --r2-interval $R2Interval"
}

$action = New-ScheduledTaskAction -Execute $pythonExe -Argument $arguments
$triggers = @(
    (New-ScheduledTaskTrigger -AtLogOn -User $user)
    (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1))
)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([timespan]::Zero) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

$existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($existing.State -eq 'Running') {
    Stop-ScheduledTask -TaskName $name
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers `
    -Principal $principal -Settings $settings -Description 'Collect local Adify monitoring textfiles.' `
    -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State
