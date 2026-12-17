"""Issue a one-use, email-bound pilot invitation; deliver it privately yourself."""
import argparse
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit


def issue(email, secret, hours=24, now=None):
    email = email.strip().lower()
    if len(email) > 254 or len(email.split('@')[0]) > 64 or not email.isascii() or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email, flags=re.ASCII):
        raise ValueError('A valid email is required')
    if len(secret) < 32 or not 1 <= hours <= 168:
        raise ValueError('Invite secret must have 32 characters; lifetime must be 1..168 hours')
    claim = {'email': email, 'exp': int((time.time() if now is None else now) * 1000) + hours * 3600000,
             'nonce': secrets.token_hex(32)}
    encoded = base64.urlsafe_b64encode(json.dumps(claim, separators=(',', ':')).encode()).decode().rstrip('=')
    signed = 'v1.' + encoded
    return signed + '.' + hmac.new(secret.encode(), signed.encode(), hashlib.sha256).hexdigest()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--email', required=True)
    p.add_argument('--hours', type=int, default=24)
    p.add_argument('--output', type=Path, required=True, help='New private file; never stdout or a URL')
    p.add_argument('--base-url', default='https://fasthtml-on-iii-production.up.railway.app',
                   help='Target deployment HTTPS URL; override for OVHcloud')
    a = p.parse_args()
    url = urlsplit(a.base_url)
    if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('', '/'):
        p.error('--base-url must be an HTTPS origin without credentials, path, query or fragment')
    token = issue(a.email, os.environ.get('TASKFLOW_INVITE_SECRET', ''), a.hours)
    fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write('Signup: ' + a.base_url.rstrip('/') + '/signup\nEmail: ' + a.email.strip().lower() + '\nInvitation code: ' + token + '\n')
    print('Invitation saved to private file:', a.output)
