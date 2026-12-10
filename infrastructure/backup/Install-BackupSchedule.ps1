param(
  [Parameter(Mandatory)][string]$Restic,
  [Parameter(Mandatory)][string]$Python,
  [switch]$ConfigureOnly
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$resticPath = (Resolve-Path -LiteralPath $Restic).Path
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$data = Join-Path $root '.local-backups/disaster-recovery'
$keys = Join-Path $root '.local-backups/backup-secrets'
New-Item -Force -ItemType Directory $data,$keys | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
foreach ($private in $keys,$data) {
  & icacls $private /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $sid) '*S-1-5-18:(OI)(CI)F' | Out-Null
  if ($LASTEXITCODE) { throw 'Could not restrict backup directory permissions.' }
}
$key = Join-Path $keys 'restic-password'
if (-not (Test-Path -LiteralPath $key)) {
  $random = [byte[]]::new(32)
  [Security.Cryptography.RandomNumberGenerator]::Fill($random)
  [IO.File]::WriteAllText($key, [Convert]::ToHexString($random))
}
$config = Join-Path $data 'settings.json'
if (-not (Test-Path -LiteralPath $config)) {
  $secure = '.local-backups/security-tools/.env.local-security'
  $envFiles = @('.env')
  $composeFiles = @('docker-compose.yml')
  if (Test-Path -LiteralPath (Join-Path $root $secure)) {
    $envFiles += $secure
    $composeFiles += 'docker-compose.secure.yml'
  }
  $settings = @{
    project = 'ecommerce-platform'; directory = $data; restic = $resticPath
    password_file = $key; env_files = $envFiles; compose_files = $composeFiles
    host_files = @('.env', $secure, 'frontend/.env.local', '.local-backups/observability-main/grafana.env')
    limit_bytes = 8GB; min_free_bytes = 1GB
  }
  [IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Depth 5))
}
$script = Join-Path $PSScriptRoot 'backup.py'
& $pythonPath $script --config $config init
if ($LASTEXITCODE) { throw 'Restic backup initialization failed.' }
if ($ConfigureOnly) { return }
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument ('"{0}" --config "{1}" tick' -f $script,$config) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 5)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $user
$options = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'JebicksonShop Backup' -Action $action -Trigger @($trigger,$logon) -Principal $principal -Settings $options -Description 'Poll for encrypted local JebicksonShop database and file backups' -Force | Out-Null
Get-ScheduledTask -TaskName 'JebicksonShop Backup' | Select-Object TaskName, State
