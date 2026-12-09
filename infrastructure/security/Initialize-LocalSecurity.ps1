param(
    [string]$Project = 'ecommerce-platform',
    [string]$BaseEnvironment = '.env',
    [string]$Credentials = '.local-backups/security-tools/.env.local-security',
    [string[]]$ComposeOverrides = @(),
    [switch]$ProvisionDatabaseRoles
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $repo
try {
    $resolvedCredentials = [IO.Path]::GetFullPath((Join-Path $repo $Credentials))
    $ignored = Join-Path $repo '.local-backups'
    if (-not $resolvedCredentials.StartsWith($ignored + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Credentials must be under the Git-ignored .local-backups directory.'
    }
    node (Join-Path $PSScriptRoot 'initialize-credentials.mjs') $resolvedCredentials
    if ($LASTEXITCODE -ne 0) { throw 'Credential generation failed.' }
    if (-not $ProvisionDatabaseRoles) { return }

    $values = @{}
    Get-Content -LiteralPath $resolvedCredentials | ForEach-Object {
        $key, $value = $_ -split '=', 2
        $values[$key] = $value
    }
    $compose = @('--env-file', $BaseEnvironment, '-p', $Project, '-f', 'docker-compose.yml')
    foreach ($file in $ComposeOverrides) { $compose += @('-f', $file) }
    $databases = [ordered]@{ user = 'users'; product = 'products'; order = 'orders'; payment = 'payments'; delivery = 'delivery'; notification = 'notifications'; support = 'support' }
    foreach ($service in $databases.Keys) {
        $db = $databases[$service]
        $database = "${db}_db"
        $role = "shop_$service"
        $password = $values['HARDENED_DB_' + $service.ToUpperInvariant() + '_PASSWORD']
        if ($password -notmatch '^[a-f0-9]{64}$') { throw "Invalid credential for $service." }
        $sql = @"
BEGIN;
SELECT 'CREATE ROLE $role LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$role') \gexec
ALTER ROLE $role WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '$password';
REVOKE CONNECT, TEMP ON DATABASE $database FROM PUBLIC;
GRANT CONNECT ON DATABASE $database TO $role;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO $role;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO $role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO $role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO $role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO $role;
SELECT 'REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM $role' WHERE to_regclass('public.alembic_version') IS NOT NULL \gexec
COMMIT;
"@
        $result = $sql | docker compose @compose exec -T "postgres-$db" sh -ec 'psql -Xq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' 2>&1
        if ($LASTEXITCODE -ne 0) { throw "Role provisioning failed for $database. Inspect PostgreSQL error diagnostics locally without exposing credentials." }
        "Provisioned restricted account for $database."
    }
} finally {
    Pop-Location
}
