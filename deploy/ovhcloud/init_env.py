"""Create private first-boot credentials; never overwrite existing secrets."""
import argparse
import os
from pathlib import Path
import re
import secrets


def validate(values):
    domain = values.get('TASKFLOW_DOMAIN', '')
    if len(domain) > 253 or not re.fullmatch(r'(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}', domain):
        raise ValueError('TASKFLOW_DOMAIN must be a DNS hostname, without scheme or port')
    for key in ('ACME_EMAIL', 'TASKFLOW_ADMIN_EMAIL'):
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', values.get(key, '')):
            raise ValueError(f'{key} must be an email address')
    for key, minimum in (('TASKFLOW_SESSION_SECRET', 32), ('TASKFLOW_INVITE_SECRET', 32), ('TASKFLOW_ADMIN_PASSWORD', 16)):
        value = values.get(key, '')
        if len(value) < minimum or any(c in value for c in '\r\n\x00'):
            raise ValueError(f'{key} must contain at least {minimum} characters and no control separators')
    for value in values.values():
        if not re.fullmatch(r'[A-Za-z0-9_@.+:/=-]+', value):
            raise ValueError('Env values must be unquoted, single-line safe tokens (use generated credentials)')


def read_env(path):
    values = {}
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        key, sep, value = line.partition('=')
        if not sep or not re.fullmatch(r'[A-Z][A-Z0-9_]*', key) or key in values:
            raise ValueError('Invalid or duplicate env key')
        values[key] = value
    validate(values)
    return values


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--domain', required=True)
    p.add_argument('--email', required=True, help='ACME contact and initial account email')
    p.add_argument('--output', default='.env.ovhcloud')
    a = p.parse_args()
    values = {'TASKFLOW_DOMAIN': a.domain, 'ACME_EMAIL': a.email,
              'TASKFLOW_ADMIN_EMAIL': a.email, 'TASKFLOW_ADMIN_PASSWORD': secrets.token_urlsafe(24),
              'TASKFLOW_SESSION_SECRET': secrets.token_urlsafe(48),
              'TASKFLOW_INVITE_SECRET': secrets.token_urlsafe(48)}
    validate(values)
    fd = os.open(a.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        for key, value in values.items():
            f.write(f'{key}={value}\n')
    print(f'Created {a.output} (mode 600). Read initial credentials privately; do not commit this file.')


if __name__ == '__main__':
    main()
