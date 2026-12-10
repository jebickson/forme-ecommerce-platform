param(
  [string]$Rclone = '.local-backups/backup-tools/rclone-v1.76.1-windows-amd64/rclone.exe',
  [switch]$Authenticate
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $root
try {
  $program = (Resolve-Path -LiteralPath $Rclone).Path
  $keyDir = Join-Path $root '.local-backups/backup-secrets'
  $settingsFile = Join-Path $root '.local-backups/disaster-recovery/settings.json'
  $settings = Get-Content -Raw -LiteralPath $settingsFile | ConvertFrom-Json -AsHashtable
  $config = Join-Path $keyDir 'rclone-drive.conf'
  $password = Join-Path $keyDir 'restic-drive-password'
  $destination = 'rclone:shopdrive:jebicksonshop-encrypted'
  if ($settings.ContainsKey('offsite') -and $settings.offsite -ne $destination) {
    throw 'A different off-device destination is already configured.'
  }
  New-Item -Force -ItemType Directory $keyDir | Out-Null
  $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  & icacls $keyDir /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $sid) '*S-1-5-18:(OI)(CI)F' | Out-Null
  if ($LASTEXITCODE) { throw 'Unable to protect the off-device credentials directory.' }
  if (-not (Test-Path -LiteralPath $password)) {
    $bytes = [byte[]]::new(32)
    [Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    [IO.File]::WriteAllText($password, [Convert]::ToHexString($bytes))
  }
  $settings.offsite = $destination
  $settings.offsite_password_file = $password
  $settings.rclone = $program
  $settings.rclone_config = $config
  if (-not $settings.ContainsKey('offsite_limit_bytes')) { $settings.offsite_limit_bytes = 2GB }
  $temporary = "$settingsFile.$([guid]::NewGuid().ToString('N')).tmp"
  [IO.File]::WriteAllText($temporary, ($settings | ConvertTo-Json -Depth 6))
  [IO.File]::Move($temporary, $settingsFile, $true)
  if (-not $Authenticate) {
    'Drive destination prepared. Run this script with -Authenticate to sign in.'
    return
  }

  $remotes = @(& $program --config $config listremotes --ask-password=false 2>$null)
  if ($remotes -contains 'shopdrive:') {
    # Existing private remote credentials stay in the file.
    'The dedicated Drive remote already exists.'
  } else {
    'Complete the Google consent screen in your browser. No backup repository will be created.'
    & $program --config $config config create shopdrive drive scope drive.file --no-output
    if ($LASTEXITCODE) { throw 'Drive authorization did not finish.' }
  }
  $quota = & $program --config $config about shopdrive: --json --ask-password=false
  if ($LASTEXITCODE) { throw 'Drive authentication or the quota read did not succeed.' }
  $free = ($quota | ConvertFrom-Json).free
  if ($null -eq $free) { throw 'The account did not provide verifiable free storage.' }
  "Google Drive authorization verified. Available bytes: $free."
  'The encrypted repository has not been initialized. Upload requires separate approval.'
} finally {
  Pop-Location
}
