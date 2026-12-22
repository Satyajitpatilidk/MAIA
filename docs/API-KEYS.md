# API key operations

## Release

Apply Revision 13 migration `r13_0021` after verifying the target and backup under the [PostgreSQL runbook](hostinger-postgresql-operations.md). The migration adds `misa_credential_selections`. Verify that the restricted runtime role can select, insert, update and delete records there. Keep the same credential encryption key and app signing secret across instances. Serve production traffic over HTTPS. Restart the API and all workers together. Without the migration, the inventory is read-only.

Check each feature with its existing credentials before enabling managed keys. Keep existing provider and model settings. A successful key test verifies the indicated provider operation only. It cannot establish model access, billing capacity or permission to perform every feature. Existing generic provider records are separate from runtime selections.

## Change a credential

1. Open **Administration ? API Keys** as Super Admin. Check the source and identifier. The identifier is a keyed fingerprint. Stored plaintext is never returned.
2. Use **Replace or switch source**. Managed secrets are encrypted. Environment values stay in server configuration. Discovery settings can also come from `.env.discovery.local` and process variables. Restart services after editing configuration. For Facebook Login, follow [Instagram setup](instagram-facebook-login.md).
3. Test with the intended account. The Exa test uses one search. The other checks use model listing, account reads, credit information or a fixed public IP lookup. Test requests consume provider quota.
4. Review the replacement and confirm within ten minutes. Only the initiating Super Admin can activate the tested version. Refresh if another action changed the revision. A failure leaves the active selection unchanged.
5. Test the selected source and verify an actual feature in a test account. New operations resolve the choice at runtime. In-flight work may finish with its prior settings. Compare identifiers and loaded environment configuration on separate instances if results differ.

## Recovery and monitoring

Use **Check previous key** within 24 hours, then confirm activation following the new test. An environment selection refers to the loaded configuration. It does not restore overwritten file contents. Restore prior environment values separately if needed. Disabling a selection prevents automatic credential fallback. Provider revocation is separate. Stop changes and restore a tested selection before any application downgrade. Dropping the table discards managed secrets and restores legacy selection behavior.

Monitoring is opt-in per provider. Scheduled checks normally run about every six hours, with earlier retries after failures. Exa requires manual testing to avoid repeated paid searches. Super Admin notifications cover failures and known expiry thresholds at 14, 7, 3 and 1 days. No expiry estimate is inferred when the provider omits it. Review the most recent activity in the dashboard. Full provider errors and credential values must stay out of support requests.
