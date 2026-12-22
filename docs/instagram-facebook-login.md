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

1. Open **Administration ? API Keys** as a Super Admin. The write controls require migration `r13_0021`.
2. On Instagram Graph API, choose **Reconnect Facebook** and authorize the linked Page. The initiating session must remain active.
3. Select **Replace or switch source ? Facebook Login**. Check the account ID and creation time, especially after reconnecting the same account.
4. Choose **Test replacement**. This checks profile, recent media and insights. Enter an eligible professional username to check Business Discovery as well.
5. Check the proposed account and identifier. Select **Activate** within ten minutes. Run **Test active** and verify the intended research feature. The previous selection can be retested for up to 24 hours.

The requested scopes are `instagram_basic`, `instagram_manage_insights`, `pages_show_list`, and `pages_read_engagement`. Meta may require app review or additional role-specific access depending on who uses the app and how the Page is managed.

## Data and token behavior

For manual credentials, set `META_ACCESS_TOKEN`, `META_INSTAGRAM_ACCOUNT_ID` and `META_APP_SECRET` in the root `.env` and restart the API. In **Administration ? API Keys**, select **Replace or switch source ? Environment** to test those settings. Alternatively select a managed credential and enter the numeric account ID. The Integrations Graph test follows the active selection. Until an explicit change, research keeps the existing verified default Facebook Login connection where available, then uses environment settings.

- The adapter makes read-only GET requests to `graph.facebook.com`. It does not publish, delete, message, or modify content.
- Research reads the account profile, at most the 12 most recent media items, and the `reach`, `accounts_engaged`, and `total_interactions` account metrics for the current daily reporting period.
- Media pagination is bounded. Unsupported or unavailable metrics are reported as absent; provider error bodies and credentials are not returned.
- Access tokens are encrypted at rest and omitted from API responses. HTTP client logs redact OAuth codes and token/app-secret query values; the OAuth callback query is removed from application access-log scope after its required fields are captured.
- The Facebook user expiry and Page token expiry are independent. Missing expiry means unknown. A legacy inherited user expiry no longer blocks a Page request. Debugging requires the matching app and access to Meta diagnostics.
- A healthy user token with a reported expiry within two hours can request an exchange. Meta decides eligibility. A successful renewal must pass a new test and receive confirmation. Reconnect after revocation or failed authorization. A rate limit calls for waiting, not another token exchange.
- Reconnecting stages another encrypted login record. The current selection remains intact until activation. Disabling a MISA credential stops new lookups through that selection. To revoke provider access, use Meta?s own controls.

See [API key operations](API-KEYS.md) for deployment, monitoring and recovery. Live Meta access requires a successful authorized test against the intended account.
