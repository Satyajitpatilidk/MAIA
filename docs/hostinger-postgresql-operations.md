# Hostinger PostgreSQL Operations

## Verified connection (12 December 2026)

The development workstation is connected to the Hostinger cloud PostgreSQL server through an SSH local forward:

```text
Workstation 127.0.0.1:15432
  -> SSH tunnel to srv1931647.hstgr.cloud
  -> PostgreSQL 127.0.0.1:5432 on the Hostinger host
  -> database misa
```

The live server reported PostgreSQL `14.25 (Ubuntu 14.25-0ubuntu0.22.04.2)`. The migration and runtime URLs both target `127.0.0.1:15432/misa` through this tunnel and use separate PostgreSQL roles. The local tunnel is provided by Windows OpenSSH (`ssh.exe`); the database is hosted remotely, not in a local PostgreSQL installation.

This check used the configured connection and a read-only query for `current_database()`, server address, port, and version. It did not print or record connection credentials.

## Current schema state

At the time of verification, `misa_alembic_version` contained `r13_0012`. Migration `r13_0013` adds the owner-private competitor LinkedIn screenshot-analysis records and index. The database doctor reported this table as missing and `r13_0013` as pending.

The migration has **not** been applied. Applying it will change the Hostinger database reached through the SSH tunnel.

## Temporary LinkedIn storage (14 December 2026)

Temporary LinkedIn storage is active by default on this backend. Screenshots stay in the private storage folder under `linkedin-temporary/`. A separate `linkedin-temporary.sqlite3` file holds the prompt, analysis status, image references and results. PostgreSQL still verifies the signed-in owner and approved competitor. This works at revision `r13_0012` without a schema change.

Records disappear from history, image access and new recommendation briefs seven days after creation. Cleanup runs at startup and hourly while the API runs. The files survive API restarts and belong to this backend only. The retention period applies to LinkedIn analysis records and their screenshots. Separately saved drafts and provider-side data have their own lifecycles.

For permanent storage, first verify the backup and isolated restore, apply `r13_0013`, and transfer and verify any still-needed records and image references. Handle the private screenshot files separately. Switch `LINKEDIN_STORAGE` from `temporary` to `database` only after verification. Switching modes does not transfer records or expire the retired local store automatically.

## Required backup and restore verification

The repository migration workflow requires a native backup and a successful restore rehearsal before upgrading an existing database. Do not invent or reuse reference IDs without completing those steps.

1. Create a Hostinger/PostgreSQL backup using the provider's supported backup or export process.
2. Restore it to an isolated disposable database, not the live `misa` database, and verify the restore.
3. Record non-secret references for the backup and restore test, the verifier's identity, and the verification time.
4. Supply these values to the guarded migration command as environment variables in the operator's PowerShell session:

   ```powershell
   $env:MISA_BACKUP_REFERENCE = "<completed-backup-reference>"
   $env:MISA_RESTORE_TEST_REFERENCE = "<successful-restore-test-reference>"
   $env:MISA_BACKUP_VERIFIED_BY = "<verifier-name>"
   $env:MISA_BACKUP_VERIFIED_AT = "<ISO-8601 timestamp with timezone>"
   ```

5. From `backend`, run the read-only doctor, then the explicit migration command, then the doctor again:

   ```powershell
   .\venv\Scripts\python.exe -m app.cli db doctor
   .\venv\Scripts\python.exe -m app.cli db migrate --confirm-main-misa
   .\venv\Scripts\python.exe -m app.cli db doctor
   ```

The final doctor should report revision `r13_0013` and no missing expected application tables. The migration command validates the MISA database target, uses a migration lock, and records the supplied backup/restore verification in the audit log. Keep the SSH tunnel active for the entire doctor and migration sequence. See [MISA setup](../README-MISA.md) and [database operations](local-phase1-databases.md) for the general deployment workflow.

### One-off native backup and restore helper

The repository includes [hostinger_migration_backup_check.py](../backend/scripts/hostinger_migration_backup_check.py) for an operator who has PostgreSQL client tools and a separate empty restore-test database. It takes a custom-format `pg_dump` archive, checks the archive, restores it into the test database without dropping objects, and verifies the restored schema revision. It does not create the restore database, access the Hostinger panel, or migrate the live database.

The current `misa_migrator` role does not have `CREATEDB`, so create the separate test database through an authorized Hostinger/PostgreSQL administration path first. Install PostgreSQL client tools providing `pg_dump` and `pg_restore`. From `backend`, set the restore-test connection URL without printing it, then run:

```powershell
$env:MISA_RESTORE_TEST_DATABASE_URL = "<connection URL for empty misa_restore_test database>"
.\venv\Scripts\python.exe .\scripts\hostinger_migration_backup_check.py --verified-by "<verifier name>"
```

By default the helper stores the backup and verification record under the operating system's temporary directory. Keep the archive private and retain it in the approved backup location before cleanup. On success, it prints the four non-secret migration evidence assignments; set those in the same PowerShell session before running `db migrate`. The current workstation did not have `pg_dump`/`pg_restore`, and a new SSH shell login was not available when this note was written, so this helper has not yet been executed against Hostinger.
