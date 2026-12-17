# Authentication and GitHub OAuth

TaskFlow password login and GitHub OAuth share one application-session authority: `auth`, backed by `state`. Production is [iii Cloud](https://fasthtml-on-iii.iii.cloud/login); see [deployment configuration](deployment/DEPLOYMENT.md#configuration). OAuth is implemented but was not enabled/tested by the December 17 cloud rollout.

## Password and session flow

1. `GET /login` renders a CSRF-protected form; `POST /login` invokes `auth::login`. Auth normalizes email, rate-limits attempts and verifies scrypt hashes with timing-safe comparison. Limits: 10/email and 50/known non-loopback IP per 15 minutes. Unknown/loopback peer IPs are not placed into a shared IP bucket; use an ingress rate limit as needed.
2. Auth mints a cryptographically random 64-hex session id, stored with verified user/tenant/expiry in private `auth:v2:sessions` state. Backend expiry is seven days; the FastHTML browser cookie has a 24-hour max age. The UI places only the token, CSRF and transient OAuth state in the signed cookie and redirects to `/dashboard`.
3. Protected routes revalidate `session_id` through `auth::verify`; verified user/tenant context is server-derived, not supplied by form fields. CSRF is checked on mutating requests. Invalid sessions fail closed; infrastructure verification errors are not authentication success.
4. `POST /logout` revokes the authoritative record and clears the browser cookie. SSE extracts the opaque bearer from the browser cookie envelope and still calls `auth::verify`; it does not trust identity claims. Do not expose cookies/session tokens in logs or source.

The initial cloud admin is provisioned by managed PostgreSQL bootstrap, not demo signup. Do not enable `TASKFLOW_DEMO_MODE` on public deployments. Public registration is open via email/password or configured GitHub OAuth. Email/password signup does not verify control of the mailbox; do not infer identity or permissions from an email alone. Invitation codes and review routes are retired.

## GitHub OAuth setup

GitHub proves external identity; it never becomes the application-session authority. Use a classic **OAuth App**, not a GitHub App. In [GitHub Developer settings](https://github.com/settings/developers), choose **OAuth Apps → New OAuth App**, then generate a client secret. No private key, installation or webhook is needed. Use separate registrations for local and production (one callback per OAuth App).

| Setting | Local development | iii Cloud production |
|---|---|---|
| Homepage URL | `http://localhost:3111/` | `https://fasthtml-on-iii.iii.cloud/` |
| Authorization callback URL | `http://localhost:3111/redirect/github` | `https://fasthtml-on-iii.iii.cloud/redirect/github` |
| `TASKFLOW_PUBLIC_BASE_URL` | `http://localhost:3111` | `https://fasthtml-on-iii.iii.cloud` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Local OAuth App credentials | Production OAuth App credentials |
| `TASKFLOW_ENV` | `development` | `production` (default) |

Use the browser-visible origin, not the VM gateway or engine address; no path, query or fragment. HTTP is for local loopback only; production requires HTTPS. In local Compose, put the values in private `.env.taskflow` (retain `TASKFLOW_SESSION_SECRET`); merely setting `.env` does not deliver them to UI. Restart through the existing daemon. In iii Cloud, store the values in **Config & secrets** and explicitly pass all three OAuth values to `ui` (check **Read by**); storing them alone is insufficient because the manifest example declares the session and optional OAuth settings. Deploy the changed config. The control is hidden unless all three OAuth values exist.

## OAuth sign-in, signup and linking

- **Email:** `/signup` creates a separate personal workspace transactionally, requires a password of at least 12 characters, and redirects to `/login`. Duplicate registration cannot change an existing password or tenant. Password login never silently provisions an account in normal production mode.
- **GitHub:** both `/login/github` and `/signup/github` use the same flow. The UI creates single-use browser and server-side state (10-minute expiry). `/redirect/github` verifies state, exchanges the authorization code server-side and requires GitHub's verified primary email. A returning linked identity signs in; a new identity creates a private tenant, user and provider-subject binding transactionally. Both reach `/dashboard`.
- **Existing account:** sign in normally, open **Account → Link GitHub** (`POST /account/github/link`). The callback must match the initiating session and verified primary email, and cannot link a subject already linked elsewhere. A matching email alone never grants access; the user must authenticate to the existing account first. Returning GitHub sign-in resolves to the same local `users.id`.
- **Administrator bootstrap:** `TASKFLOW_ADMIN_EMAIL` and initial password provision the first account only. The retired invitation-review endpoints no longer exist. Neither provider claims nor an email string grant administrative privileges.

Callbacks consume state; failures redirect with generic errors. Provider access tokens and refresh tokens are not stored in TaskFlow sessions. Disable the GitHub control by removing one of the three OAuth settings and redeploying; this does not remove identity bindings or revoke existing TaskFlow sessions.

## Verify after enabling OAuth

Confirm `/login` displays the GitHub option; check the registered callback URL byte-for-byte if rejected. Exercise a new GitHub identity and a returning or explicitly linked identity in isolated test accounts, and verify redirect to `/dashboard`, logout/revocation and no accidental account linking. If the control is absent, confirm UI receives the actual three environment values and the new deployment uses them. Do not log provider tokens or share secrets.

Source: [`auth/src/service.ts`](../workers/auth/src/service.ts), [`ui/src/auth.py`](../workers/ui/src/auth.py), [`ui/src/oauth.py`](../workers/ui/src/oauth.py), [`ui/src/routes/login.py`](../workers/ui/src/routes/login.py).
