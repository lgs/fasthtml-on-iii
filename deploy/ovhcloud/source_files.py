"""Filter Git's NUL-delimited source list without excluding backup implementation."""
from pathlib import Path
import sys


def allowed(path):
    p = Path(path)
    if p.parts and (p.parts[0] in ('data', 'config') or p.parts[0].startswith('backup')):
        return False
    if p.suffix.lower() in ('.pem', '.key', '.p12', '.pfx', '.db', '.sqlite', '.sqlite3'):
        return False
    return not any(part in ('runtime.env', '.release.env', '.ssh', '.aws', '.git', '.iii') or part.startswith(('id_rsa', 'id_ed25519')) or part.startswith('.env') or part in ('node_modules', '.venv', '__pycache__', '.pytest_cache') for part in p.parts)


if __name__ == '__main__':
    for raw in sys.stdin.buffer.read().split(b'\0'):
        if raw and allowed(raw.decode()) and Path(raw.decode()).is_file():
            sys.stdout.buffer.write(raw + b'\0')
