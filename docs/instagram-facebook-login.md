# Shared Instagram integration

MISA supports one application-wide, read-only Instagram Business or Creator account connected through Facebook Login. The account must be linked to a Facebook Page that the authorizing Facebook user can access. Each MISA user's research remains private; the connected account is shared input data.

## Local Meta configuration

Set these values in the ignored `.env` at the repository root and restart the API. The tracked `.env.example` is a template. Facebook Login obtains the access token after authorization, so `META_ACCESS_TOKEN` can stay blank for this flow.

```dotenv
META_APP_ID=
META_APP_SECRET=
META_GRAPH_API_VERSION=v27.0
META_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/admin/integrations/instagram/facebook-login/callback
META_INSTAGRAM_ACCOUNT_ID=
```

Register the exact callback URI in the Meta app's Facebook Login settings. Use HTTPS outside local development. `META_INSTAGRAM_ACCOUNT_ID` is optional when the Facebook login exposes exactly one linked professional account; set it to the intended account ID when multiple accounts are available. MISA refuses to choose an account arbitrarily.

The backend also requires `CREDENTIAL_ENCRYPTION_KEY`. MISA encrypts the selected Page access token before storing it in the existing application-wide integration record. The Meta app secret is used only server-side. OAuth state is single-use and expires after ten minutes.

## Connect and verify

1. Sign in as Super Admin and open **Administration → Integrations**.
2. Select **Connect Instagram with Facebook**, review the requested permissions, and authorize the linked Page.
3. If prompted by MISA after authorization, resolve the account selection or local configuration issue and reconnect.
4. Run **Test** on the resulting connection. The test verifies profile, recent media and account-insight access.
5. Select **Set default**. Only an enabled, tested default connection is available to the Instagram research agent.

The requested scopes are `instagram_basic`, `instagram_manage_insights`, `pages_show_list`, and `pages_read_engagement`. Meta may require app review or additional role-specific access depending on who uses the app and how the Page is managed.

## Data and token behavior

For manual credentials, set `META_ACCESS_TOKEN`, `META_INSTAGRAM_ACCOUNT_ID` and `META_APP_SECRET` in the root `.env` and restart the API. In **Administration → Integrations → Instagram Graph API access token**, refresh status and select **Test Graph API token**. The token test always uses the server environment. Research prefers a verified default Facebook Login connection when one exists.

- The adapter makes read-only GET requests to `graph.facebook.com`. It does not publish, delete, message, or modify content.
- Research reads the account profile, at most the 12 most recent media items, and the `reach`, `accounts_engaged`, and `total_interactions` account metrics for the current daily reporting period.
- Media pagination is bounded. Unsupported or unavailable metrics are reported as absent; provider error bodies and credentials are not returned.
- Access tokens are encrypted at rest and omitted from API responses. HTTP client logs redact OAuth codes and token/app-secret query values; the OAuth callback query is removed from application access-log scope after its required fields are captured.
- The long-lived token expiry is recorded. MISA does not automatically refresh Instagram access; on expiry, revocation or permission loss, reconnect through the Super Admin flow.
- Reconnecting the same Instagram account replaces its stored encrypted token and returns it to **UNVERIFIED**. Test it again and explicitly set it as default.
- Connecting a different Instagram account disables the other Instagram connections without deleting their records.

The implementation reuses the existing `misa_integration_connections` and `misa_system_state` tables; it adds no migration and does not create, drop, or reset a database. Backend tests use SQLite and mocked HTTP only. A live Meta connection is not verified until the owner configures the app locally, authorizes a test account and runs the integration test.
