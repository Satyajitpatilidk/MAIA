# Hostinger PostgreSQL Operations

## API key management upgrade (19 December 2026)

The guarded migration from `r13_0020` to `r13_0021` added `misa_credential_selections`. The native PostgreSQL archive `misa-pre-0021-20261219T051707Z.dump` and its verification record are in the private backup directory. The isolated PGlite rehearsal used pg_restore output without ownership or grants and normalized Windows output line endings. All 87 table counts and row digests matched the same exported snapshot of 4,937 rows before and after the table creation, removal and re-creation rehearsal.

The final doctor reported up to date. The runtime role has SELECT, INSERT, UPDATE and DELETE on the new table. No selections were populated. Only the version record and the migration audit entry changed. See [API key operations](API-KEYS.md) for activation and recovery.

## Published content upgrade (18 December 2026)

The authorised r13_0019 migration added four tables. Private backup misa-pre-0019-20261218T051526Z.sql.gz contains logical application schema and data, with a separate verification JSON. Windows application control blocked the native clients. Restore verification used isolated PostgreSQL via PGlite, compared row digests for all 4,883 records in 81 tables, and exercised the new DDL forward, backward and forward. The logical archive excludes server roles and grants. Restore only in an empty isolated database and reapply deployment grants separately. The hosted doctor subsequently reported up_to_date. All four runtime privilege checks passed on each new table. Existing counts changed only for one audit event. The approved guide remained v2.

## Traffic Intelligence upgrade (17 December 2026)

The guarded upgrade from r13_0017 to r13_0018 completed on hosted PostgreSQL. The native archive and verification record in the private .misa-backups directory share the reference misa-hostinger-20261217T114029Z-61463638f1. The isolated restore matched the source revision and table counts. Upgrade, rollback and re-upgrade passed on the restored copy. The runtime role has SELECT, INSERT, UPDATE and DELETE privileges on misa_geo_traffic. The doctor reported up_to_date with no missing tables or pending migrations.

## Geo Locator upgrade (17 December 2026)

The authorized migration from r13_0016 to r13_0017 completed on hosted PostgreSQL 14.25. The doctor reported up_to_date with no pending revisions. The runtime role has SELECT, INSERT, UPDATE and DELETE on all five new Geo Locator tables. The only change to the previous 75 table counts was one additional audit event.

The PostgreSQL 14.25 native dump and verification record are in the private .misa-backups directory under misa-pre-0017-20261217T081410Z. Windows Application Control blocked local PostgreSQL 14.25 initialization. An isolated PostgreSQL 18.6 restore of the original archive matched the source revision and all 75 counts. The five-table schema rehearsal was rolled back. The temporary database was dropped, its server stopped and the rehearsal folder moved to the Recycle Bin.

## Verified connection (12 December 2026)

The development workstation is connected to the Hostinger cloud PostgreSQL server through an SSH local forward:

```text
Workstation 127.0.0.1:<tunnel-port>
  -> SSH tunnel to <db-host>
  -> PostgreSQL 127.0.0.1:<pg-port> on the hosted server
  -> database misa
```

The live server reported PostgreSQL `14.25 (Ubuntu 14.25-0ubuntu0.22.04.2)`. The migration and runtime URLs both target `127.0.0.1:<tunnel-port>/misa` through this tunnel and use separate PostgreSQL roles. The local tunnel is provided by Windows OpenSSH (`ssh.exe`); the database is hosted remotely, not in a local PostgreSQL installation.

This check used the configured connection and a read-only query for `current_database()`, server address, port, and version. It did not print or record connection credentials.

## Verified schema state (16 December 2026)

The guarded migration upgraded the hosted misa database from r13_0015 to r13_0016. PostgreSQL remains at 14.25. The post-upgrade doctor reported no pending revisions. All seven new brand tables were readable by the runtime role and had SELECT, INSERT, UPDATE and DELETE privileges. The existing 68 table counts were unchanged except for one added audit event.

The native pre-upgrade dump and its verification record are in the private .misa-backups directory. Restore rehearsal used an isolated PostgreSQL 18.6 instance. Its restore SQL omitted 46 unsupported pg_attver column settings. The original dump was preserved. All 68 restored table counts and the source revision matched, and the new schema was rehearsed in a rolled-back transaction. This was a cross-version rehearsal. The temporary database was dropped and the instance stopped.

### Test database cleanup

The hosted server listed no MISA test databases. The local restore database was dropped and the temporary server stopped. The rehearsal directory and 68 disposable SQLite files from pytest run 288 were moved to the Windows Recycle Bin. A follow-up scan found zero database files under the pytest directory. The original backup and its verification record remain in `.misa-backups/`.

Keep `backend/local.db`, `research_checkpoints.sqlite3` and the website and LinkedIn stores under `backend/storage_data/`. These files contain legacy application records or retained working data.

## Verified schema state (15 December 2026)

The hosted `misa` database was upgraded from `r13_0012` to `r13_0015` in one transaction under the migration lock. The operator explicitly requested a direct upgrade without backup or restore rehearsal. The audit log records `database.direct_upgrade`. This exception did not change the standard migration procedure.

Post-commit checks confirmed no pending revisions, the expected application schema, runtime data permissions on all five new tables, unchanged user/company/competitor counts, and a healthy API. The upgrade did not change the LinkedIn storage setting or transfer temporary screenshots.

## Temporary LinkedIn storage (14 December 2026)

Temporary LinkedIn storage is active by default on this backend. Screenshots stay in the private storage folder under `linkedin-temporary/`. A separate `linkedin-temporary.sqlite3` file holds the prompt, analysis status, image references and results. PostgreSQL still verifies the signed-in owner and approved competitor. This works at revision `r13_0012` without a schema change.

Records disappear from history, image access and new recommendation briefs seven days after creation. Cleanup runs at startup and hourly while the API runs. The files survive API restarts and belong to this backend only. The retention period applies to LinkedIn analysis records and their screenshots. Separately saved drafts and provider-side data have their own lifecycles.

For permanent storage, confirm the destination schema includes `r13_0013` or later, then transfer and verify any still-needed records and image references. Handle the private screenshot files separately. Switch `LINKEDIN_STORAGE` from `temporary` to `database` only after verification. Switching modes does not transfer records or expire the retired local store automatically.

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

The final doctor should report revision `r13_0021` and no missing expected application tables. The migration command validates the MISA database target, uses a migration lock, and records the supplied backup/restore verification in the audit log. Keep the SSH tunnel active for the entire doctor and migration sequence. See [MISA setup](../README-MISA.md) and [database operations](local-phase1-databases.md) for the general deployment workflow.

### Compatibility of the historical backup helper

The [backup helper](../backend/scripts/hostinger_migration_backup_check.py) compares the restored revision and MISA table counts with the same PostgreSQL snapshot used by pg_dump. The migration account lacks `CREATEDB`, so use a separately provisioned, isolated restore target.
