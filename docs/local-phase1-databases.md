# SQL Server operations on Windows

## Main MISA database

Configure the main endpoint through local deployment settings; do not commit its address. Use ODBC Driver 18 with encryption and certificate validation. The Windows client must trust the certificate chain and the expected name must match the certificate. For a connection by IP, set `SQLSERVER_HOST_NAME_IN_CERTIFICATE` to the name supplied by the DBA when necessary. This setting addresses a name mismatch. The client still needs to trust the issuer. [Microsoft ODBC guidance](https://learn.microsoft.com/en-us/sql/connect/odbc/major-version-differences)

The DBA provisions MISA and a dedicated runtime login. Map the runtime login to a database user and grant only the required data access on the MISA application tables. Keep schema changes and server administration with the database operations login. Configure `APP_DATABASE_URL` with the same endpoint and database, ODBC Driver 18, `Encrypt=yes`, and `TrustServerCertificate=no`. Supply credentials in local configuration. The app rejects administrative runtime connections and checks the connected database name.

Run the database doctor from the backend folder with the database operations configuration. In SSMS, select the intended database before running [the read-only schema inspection](../backend/scripts/sqlserver_inspect_schema.sql). It reports the server and migration version, constraint metadata, type review candidates, and row-count estimates.

## Disposable integration databases

The DBA provisions explicitly approved test databases with a dedicated test login. Restrict its permissions to these fixtures and leave it out of the sysadmin role. Configure URLs in the process environment with ODBC Driver 18 and TLS validation.

| Process setting | Exact disposable database |
|---|---|
| `TEST_SQLSERVER_URL` | `misa_phase1_test_sqlserver` |
| `TEST_SQLSERVER_ADOPTION_URL` | `misa_phase1_adoption_test_sqlserver` |
| `TEST_SQLSERVER_INCOMPATIBLE_URL` | `misa_phase1_incompatible_test_sqlserver` |

For an approved LAN endpoint, set `TEST_SQLSERVER_LAN_ENDPOINT` to the exact URL host and, if present, port. The runner validates the URL and the connected database. It rejects any database named MISA as a test target.

Run this from the backend folder.

```powershell
.\scripts\test-databases.ps1 -Engine sqlserver -RequireConfiguredTargets
```

If only the main disposable test URL is authorized, omit `-RequireConfiguredTargets` and leave the other URLs unset. The main disposable test database can be empty or already at the repository head. The API acceptance scenario writes unique synthetic records and leaves them for inspection. The adoption and mismatch cases require separate empty, one-shot fixtures.

## Main database backup and release

1. Coordinate an approved SQL Server native full backup using `WITH CHECKSUM`. Keep access-controlled backup files separate from the active database files.
2. Run `RESTORE VERIFYONLY WITH CHECKSUM`, then do an actual restore to an isolated scratch database with separate database file paths. Run `DBCC CHECKDB` and compare the application schema revision and representative data or workflow results. Record the restore evidence. [Microsoft backup and restore checksums](https://learn.microsoft.com/en-us/sql/relational-databases/backup-restore/enable-or-disable-backup-checksums-during-backup-or-restore-sql-server)
3. Include `STORAGE_LOCAL_DIR` and the configured SQLite `RESEARCH_CHECKPOINT_URL` in the recovery set. Pause writes or use a consistent backup or snapshot. Verify that a restored record can open its associated file.
4. Record `MISA_BACKUP_REFERENCE`, `MISA_RESTORE_TEST_REFERENCE`, `MISA_BACKUP_VERIFIED_BY`, and `MISA_BACKUP_VERIFIED_AT` in the migration process environment. With explicit approval, use the database operations login and run `python -m app.cli db migrate --confirm-main-misa`. Run the doctor again before starting the updated API and workers.

## Research process recovery

Stop the previous API or worker executors before running `python -m app.cli research recover --job-id JOB_UUID --confirm-workers-stopped`. A saved queued command can be resubmitted through Celery or processed in local mode. Recovery marks an interrupted running job and its unfinished running attempts failed so the owner can retry or start a new analysis. Completed work is preserved. Celery and Redis remain the queue architecture. Live provider and broker restart verification are separate.
