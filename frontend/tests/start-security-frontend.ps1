$ErrorActionPreference = "Stop"

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
  $stateDir = 'playwright/.auth/security'
  $isolatedSite = Join-Path $stateDir 'site'
  $adminLine = Get-Content (Join-Path $stateDir 'stack.env') |
    Where-Object { $_ -like 'ADMIN_USER_IDS=*' } | Select-Object -First 1
  if (-not $adminLine) { throw 'Register the isolated test accounts before starting Next.js.' }

  New-Item -ItemType Directory -Path $isolatedSite -Force | Out-Null
  Copy-Item -Path 'src', 'public' -Destination $isolatedSite -Recurse -Force
  Copy-Item -Path 'next.config.ts', 'package.json', 'package-lock.json', 'tsconfig.json', 'components.json' -Destination $isolatedSite -Force

  $env:ADMIN_USER_IDS = $adminLine.Substring('ADMIN_USER_IDS='.Length)
  $env:SUPPORT_AGENT_USER_IDS = ''
  $env:APP_ORIGIN = 'http://localhost:13208'
  $env:USER_SERVICE_URL = 'http://127.0.0.1:18201'
  $env:NOTIFICATION_SERVICE_URL = 'http://127.0.0.1:18207'
  foreach ($service in 'PRODUCT', 'CART', 'ORDER', 'PAYMENT', 'DELIVERY', 'SUPPORT') {
    Set-Item -Path "Env:${service}_SERVICE_URL" -Value 'http://127.0.0.1:1'
  }

  node node_modules/next/dist/bin/next dev $isolatedSite --hostname localhost --port 13208
  exit $LASTEXITCODE
}
finally {
  Pop-Location
}
