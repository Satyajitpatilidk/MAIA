# Database and Identity Baseline Review

Historical review date: 30 November 2026

This document records the baseline review that led to the Revision 13 owner-private MISA design. Use [README-MISA.md](../README-MISA.md) and [local-phase1-databases.md](local-phase1-databases.md) for current deployment operations.

## Baseline findings

The original prototype used organizations, invitations, shared workspaces and organization-scoped data. It was not compatible with the current private-user product model.

The Revision 13 implementation replaces that model with:

- Direct owner-user relationships
- Provisioned accounts instead of public signup
- Super Admin, Admin and User roles
- Owner-scoped Company Context, competitors, research, chat, reports and files
- Explicit scoped grants for exceptional cross-user access
- MISA-prefixed application tables
- Additive migration history
- Controlled database adoption and migration commands

## Database target

PostgreSQL is the primary target for new deployments. The application separates:

- `DATABASE_URL`: migration/operator connection
- `APP_DATABASE_URL`: restricted runtime connection

Both must target the same database endpoint and PostgreSQL database. The runtime role must not have migration, owner or superuser-level privileges.

SQLite remains valid for disposable tests and the implemented research checkpoint adapter. It is not a substitute for the production application database.

SQL Server support remains in the codebase for legacy/compatibility operations. It requires a dedicated MISA database, certificate validation and a separate runtime login. Live SQL Server acceptance remains deployment-specific evidence.

## Safety rules

- Never run migrations automatically at API startup.
- Verify the selected database and schema before management commands.
- Do not target an unrelated or customer database for disposable tests.
- Preserve unrelated tables and migration history.
- Refuse incompatible application-shaped schemas.
- Use native backup and restore verification before modifying an existing main database.
- Never return database credentials or URL details in API or CLI errors.
- Use separate migration and restricted runtime roles.

## Migration namespace

The active chain is `backend/alembic_revision13`. It creates MISA-prefixed tables and uses `misa_alembic_version`.

Existing data must be handled through explicit adoption or migration review. The application must not stamp, rename or overwrite a schema automatically.

## Ownership model

The core relationships are:

```text
UserAccount
  -> CompanyContext
  -> Competitor
  -> ChatConversation
  -> ResearchJob
  -> Report
  -> FileAsset
  -> Notification
  -> Profile and preferences
```

Children of a user-owned parent are not writable merely because their IDs are known. Authorization must resolve the authenticated owner and parent ownership before every operation.
