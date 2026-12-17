"""Verify public TLS, readiness, and the private control-plane boundary."""
import argparse
import time
import urllib.error
import urllib.request


def status(url, method='GET'):
    req = urllib.request.Request(url, method=method, data=b'{}' if method == 'POST' else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def check(base):
    base = base.rstrip('/')
    for attempt in range(30):
        try:
            if all(status(base + path) == 200 for path in ('/readyz', '/edge-readyz', '/login')):
                break
        except (OSError, urllib.error.URLError):
            pass
        if attempt == 29:
            raise RuntimeError('Public HTTPS/readiness checks failed; check DNS, ACME and worker logs')
        time.sleep(3)
    for path in ('/ws', '/invoke', '/engine/functions/invoke', '/database/query', '/auth/state/get', '/tasks/dispatch', '/audit/record'):
        for method in ('GET', 'POST'):
            code = status(base + path, method)
            if code != 404:
                raise RuntimeError(f'Unexpected public control-plane route: {method} {path} ({code})')
    print(f'PASS: {base}: readiness, login, verified TLS and private route boundary')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_url')
    args = parser.parse_args()
    if not args.base_url.startswith('https://'):
        parser.error('Use HTTPS; certificate verification is mandatory')
    check(args.base_url)
