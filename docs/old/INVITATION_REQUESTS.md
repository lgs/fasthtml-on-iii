# Historical invitation request workflow

> Retired. Public registration no longer uses invitation requests or codes. See [current authentication](../OAUTH-PROCESS.md).

Visitors use `/request-invitation` and choose live app sandbox access, private GitHub repository access, or both. The form requires at least one selection. Requests are normalized, rate-limited and deduplicated by email; repeated requests add selections without resetting status or queue position. The public response does not reveal existing requests. Legacy labels may mention an older host; current TaskFlow production is iii Cloud.

## Enable and review

1. Set `TASKFLOW_ADMIN_EMAIL` to the controlled existing account in the auth environment. Set `TASKFLOW_SIGNUP_ENABLED=1` and a distinct private `TASKFLOW_INVITE_SECRET` of at least 32 characters to enable redemption; without the secret, approval/replacement cannot issue a code. Keep demo signup disabled. See [cloud configuration](../deployment/DEPLOYMENT.md#configuration).
2. Sign in as that account at <https://fasthtml-on-iii.iii.cloud/login>, then open `/admin/invitations`. The auth worker checks the authoritative local session email; GitHub alone does not grant admin access. See [authentication](../OAUTH-PROCESS.md#oauth-sign-in-signup-and-linking).
3. Review the latest 200 requests; approve or reject. Approval reveals a single-use, email-bound code valid for 24 hours. Copy it before leaving and privately send it with the `/signup` URL. Repository access must be granted separately in GitHub; an invitation code does not grant it. There is no automatic email delivery.
4. On approved requests for users without an account, **Generate replacement code** produces a new code. Earlier unexpired codes remain valid until independently redeemed/expired; generating a replacement does not revoke them. Pending/rejected requests and existing accounts cannot use replacement.

The PostgreSQL baseline includes invitation redemption, requests and access selections. Local SQLite uses migrations 003–006; migration 005 adds access flags (legacy requests are sandbox-only). Follow the [local offline upgrade](../deployment/DEPLOYMENT.md#local-existing-database) for existing SQLite. Do not execute single migration files directly or edit applied checksums. No cloud invitation onboarding was exercised in the migration session; verify with approved test data before enabling publicly. Retain requests under the operational privacy/retention policy.
