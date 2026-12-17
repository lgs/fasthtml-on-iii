# Issue a TaskFlow invitation on OVHcloud

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


This guide covers the full owner workflow: connect to the OVHcloud VPS, use
root privileges to retrieve the deployment's invitation signing secret, and
create a private invitation file for a new user. You need the SSH host or alias
used for deployment and permission to use `sudo` on that VPS.

## Public access requests (preferred)

Visitors use `/request-invitation` for sandbox access, private GitHub repository
access, or both. The configured `TASKFLOW_ADMIN_EMAIL` account reviews selections
at `/admin/invitations`. Sandbox approval generates a signup invitation; GitHub
repository membership must be granted separately. The form does not automate it.
Before enabling this flow, deploy the latest schema using the
[upgrade runbook](LEGACY_DEPLOYMENT.md#invitation-access-schema-upgrade). Normal OVHcloud
releases back up and migrate the persistent volume before starting workers.
See [invitation requests](../../INVITATION_REQUESTS.md) for privacy and review details.

The steps below are the fallback for manually issuing a **sandbox signup code**;
they do not process repository requests or grant GitHub permissions.

## 1. Connect to the VPS

From your local terminal, connect with the SSH user and host configured for
your server. For example:

```sh
ssh ubuntu@YOUR_VPS
```

Replace `ubuntu@YOUR_VPS` with your actual SSH target. If the deployment uses
an SSH alias, use that instead. The SSH host key should already be verified.

## 2. Read the deployed invitation secret

The deployment keeps its runtime environment in `/etc/taskflow/runtime.env`,
with root-only permissions. On the VPS, run:

```sh
sudo grep '^TASKFLOW_INVITE_SECRET=' /etc/taskflow/runtime.env
```

Copy the value after `=` into a private password manager or other secure
temporary location. Treat it as a credential: do not paste it into chat, an
issue, a command argument, or a log. Then leave the VPS:

```sh
exit
```

If you retained the private `.env.ovhcloud` file used for deployment, it has
the same value. You can use that copy instead of connecting to the server:

```sh
grep '^TASKFLOW_INVITE_SECRET=' .env.ovhcloud
```

The local file is created with mode `600`; keep it private. Never generate a
replacement secret just to issue an invitation. The running deployment will
reject codes signed with a different secret.

## 3. Generate an invitation

From the TaskFlow repository root on your local machine, enter this command.
The prompt hides the secret as you type it, so it will not appear in shell
history. Paste the existing OVHcloud secret at the prompt:

```sh
read -r -s -p 'OVHcloud invitation signing secret: ' TASKFLOW_INVITE_SECRET
printf '\n'
export TASKFLOW_INVITE_SECRET
python3 deploy/railway/invite.py \
  --email person@example.com \
  --hours 24 \
  --base-url https://YOUR_TASKFLOW_DOMAIN \
  --output /tmp/person-invitation.txt
unset TASKFLOW_INVITE_SECRET
```

Replace `person@example.com` with the user's email and `YOUR_TASKFLOW_DOMAIN`
with the public HTTPS hostname for this OVHcloud deployment. Choose a distinct
output path for every invitation; the command refuses to overwrite an existing
file. `--hours` accepts 1 through 168 and defaults to 24.

The command creates a signed code tied to that email and expiry, and writes the
signup URL, email, and code into the output file with mode `600`. It does not
send email. Share the file contents with the user through a private channel;
never share the signing secret.

## 4. Tell the user how to register

The user opens the signup URL from the file, enters the same email address,
their invitation code, and a password of at least 12 characters. They then
sign in at `/login`. Each invitation can be redeemed once. The deployment must
have `TASKFLOW_SIGNUP_ENABLED=1` for invitation redemption to work.

## Check whether an invitation was redeemed

The database records successful redemptions in `used_invitations`. This check
can confirm whether a code was redeemed, but it cannot identify why an
unredeemed code fails: unredeemed codes are not stored in the database. An
unused code may be expired, for another email, or signed with a different
secret.

SSH to the VPS, become root, and load the deployment environment in the root
shell:

```sh
ssh ubuntu@YOUR_VPS
sudo -i
cd /opt/taskflow/current
set -a
. /etc/taskflow/runtime.env
set +a
```

Run this Python snippet. It prompts for the code without echoing it or putting
it in shell history. Set `EMAIL` to the exact email the user entered at signup.
The query goes through iii's read-only `database::query` worker; it does not
open the live SQLite file directly.

```sh
EMAIL='person@example.com' python3 - <<'PY'
import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
from getpass import getpass

token = getpass('Invitation code: ')
email = os.environ['EMAIL'].strip().lower()
secret = os.environ['TASKFLOW_INVITE_SECRET']

try:
    version, payload, signature = token.split('.')
    signed = f'{version}.{payload}'
    expected = hmac.new(secret.encode(), signed.encode(), hashlib.sha256).hexdigest()
    if version != 'v1' or not hmac.compare_digest(expected, signature):
        print("INVALID: signature does not match this deployment's invitation secret")
        sys.exit(0)

    claim = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
    if claim.get('email') != email:
        print('EMAIL MISMATCH: invitation is for a different email address')
        sys.exit(0)

    # The database stores SHA-256(nonce), never the raw invitation code.
    nonce_hash = hashlib.sha256(claim['nonce'].encode()).hexdigest()
except Exception:
    print('INVALID: malformed invitation code')
    sys.exit(0)

sql = ('SELECT email, used_at FROM used_invitations '
       'WHERE nonce = ? AND email = ? LIMIT 1')
result = subprocess.run(
    ['iii', 'trigger', 'database::query', '--engine', 'ws://127.0.0.1:49134',
     f'sql={sql}', f'params=[{json.dumps(nonce_hash)},{json.dumps(email)}]'],
    check=True, capture_output=True, text=True)

try:
    rows = json.loads(result.stdout).get('rows', [])
except Exception:
    print('Unexpected query response; inspect locally and do not share the invitation code.')
    sys.exit(1)

if rows:
    print('REDEEMED:', rows[0]['used_at'])
else:
    print('NOT REDEEMED')
PY
unset TASKFLOW_INVITE_SECRET
exit
```

Replace `ubuntu@YOUR_VPS` with your SSH target. `NOT REDEEMED` only means that
no successful redemption record exists for that code and email. It does not
prove that the invitation is currently valid; the signup form combines invalid,
expired, used, and email-mismatch cases in its error message.

For deployment setup, secret storage, and operational details, see the
[main deployment guide](../../deployment/DEPLOYMENT.md).
