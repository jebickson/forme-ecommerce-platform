# Database design

SQLAlchemy metadata generates each service's diagram and column reference.
These are definitions, independent of the records in any database. The
reference includes primary and foreign keys, nullable columns, unique and
check constraints, model-declared indexes, and a list of selected migration
DDL. Inspect the Alembic files for SQL-only indexes, extensions, functions,
triggers and later changes. The generator does not inspect a live database.

Cart owns Redis data and has no PostgreSQL database. Cross-service IDs remain
logical references, and only within-database relationships appear in ER diagrams.

## Alembic migrations

Review the target service's revision and dependency order before migration.
In a disposable project, compare `alembic current` and `alembic heads` and
apply pending revisions through that service's CI setup. For the hardened
main deployment, use the [backup-aware migration procedure](../BACKUP.md).
Preserve the original revision and recovery point until the application and
its dependent services have been verified. [Disaster recovery](../DISASTER_RECOVERY.md)
covers failed migrations, rollback decisions and isolated restore.
