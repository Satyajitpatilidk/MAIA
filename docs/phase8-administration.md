# MISA Phase 8 Administration and Integrations

## Implemented boundaries

Phase 8 uses the existing MISA identity, ownership, audit and research infrastructure. It does not replace the existing Company Context, Chat, Research or Reports implementation.

### User and permission administration

- Super Admin provisions and manages accounts.
- New Admin and User accounts can be created with a generated 20-character temporary password. The browser creates it with the Web Crypto random source, includes uppercase and lowercase letters, digits and symbols, and submits it as the account's initial password. The password is visible in the form so the administrator can copy it; the API enforces a minimum length of 12 characters.
- Admin receives read-only account monitoring only where `admin.users` read permission is effective.
- Users access only their own profile.
- Individual account overrides apply to the effective permission result.
- Cross-user detail access requires an active scoped `AdminAccessGrant`.
- Account lifecycle and permission changes create audit events.

### Profile and notifications

- Users control display name, contact details, theme, timezone, date/time formats, landing page and notification preferences.
- Login ID, role and account status remain read-only in the profile UI.
- Profile pictures are owner-scoped private file assets.
- Notifications are owner-scoped and support category, unread and date filtering.

### Providers and integrations

- Provider and integration connections are application-wide configuration records.
- Credentials are write-only and masked from list/detail responses.
- External integration defaults require an enabled verified connection.
- Same-type verified alternates may be selected by the fallback helper.
- Test records preserve simulated/unavailable/success/failure metadata.
- Instagram uses the Super Admin-managed Facebook Login workflow documented in [instagram-facebook-login.md](./instagram-facebook-login.md). Its shared Business/Creator account is read-only and becomes available to research only after a live connection test and explicit default selection.
- Agent timeout/retry configuration is versioned and new executions retain execution snapshots.

## Verification boundary

Disposable SQLite verifies migrations, API authorization, credential masking, fake/simulated tests, notification persistence, mocked Instagram Graph API behavior and Angular component/build behavior. It does not verify a production PostgreSQL deployment or live provider/external API credentials.

## Temporary LinkedIn storage (14 December 2026)

Temporary LinkedIn storage is active by default on this backend. A local SQLite sidecar stores analysis metadata and results; screenshots stay in private local storage. Records and screenshots expire after seven days, with cleanup at startup and hourly while the API runs. PostgreSQL still verifies the signed-in owner and approved competitor. The local files belong to this backend only. See [storage, cleanup and migration](hostinger-postgresql-operations.md#temporary-linkedin-storage-14-december-2026) before changing storage modes or planning migration.
