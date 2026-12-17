# OVHcloud live deployment

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


Deployed and verified on 2026-10-07 (UTC).

- Platform: Ubuntu 26.04.1 LTS, x86-64. SSH target is operator-private.
- Public URL: configured by the operator; the provider-assigned hostname is not published here.
- Release: `20261007T204213Z-e09d8417`.
- Image: `taskflow-ovhcloud:20261007T204213Z-e09d8417`.
- Successful release: `/opt/taskflow/current`.
- Persistent volume: `taskflow-ovhcloud-data`.
- Docker Engine and Compose installed from Ubuntu packages; Docker enabled at boot.
- App health: healthy; restart policy: unless-stopped.
- Administrator identity and credentials are private in local
  `.env.ovhcloud` and remote `/etc/taskflow/runtime.env`; no password is recorded here.

## Verification

- Verified public TLS, `/readyz`, `/edge-readyz`, and `/login`.
- Generic invocation, engine, database and private auth/domain routes return 404
  for GET and POST through public ingress.
- Authenticated Playwright gate passed: two invited test accounts, invalid/reused
  invitation denial, tenant isolation, Secure/HttpOnly cookies, HSTS, task
  creation/completion/deletion, logout, and subsequent sign-in. Test accounts and
  audit records remain; created tasks were deleted by the gate.
- Consistent backup downloaded to ignored `data/ovhcloud-backups/` on the operator
  host and restored into a temporary directory with integrity/inventory/checksum
  verification. This is an off-VPS copy, not a configured automated encrypted
  offsite backup service.
- Source archive regression fixed: `db/backup.py` must be included while actual
  backup directories and secrets remain excluded. Four deployment unit tests pass.

Railway was not changed and no Railway data was migrated. This VPS uses a fresh
SQLite database. External uptime alerts, scheduled encrypted offsite backups,
and OVHcloud account/network-firewall review remain operator follow-ups.

See [OVHCLOUD.md](LEGACY_DEPLOYMENT.md#ovhcloud-vps) for deployment, backup, restore and rollback.
