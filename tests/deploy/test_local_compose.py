import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LOCAL = '.taskflow-local.iii-0.27'


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    (root / 'deploy').mkdir(parents=True)
    for name in ('worker-compose.yaml', 'worker-compose.lock', 'deploy/start-compose.sh', 'deploy/iii-0.27-local.patch'):
        shutil.copy2(ROOT / name, root / name)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    iii = bin_dir / 'iii'
    iii.write_text('''#!/bin/sh
case "$1" in
    --version) echo "$TEST_III_VERSION" ;;
    call|compose) printf '%s: %s\\n' "$PWD" "$*" ;;
    *) exit 2 ;;
esac
''')
    iii.chmod(0o755)
    monkeypatch.setenv('PATH', f'{bin_dir}{os.pathsep}{os.environ["PATH"]}')
    monkeypatch.chdir(tmp_path)
    return root


def launch(root, monkeypatch, version):
    monkeypatch.setenv('TEST_III_VERSION', version)
    return subprocess.run([root / 'deploy/start-compose.sh'], capture_output=True, text=True, timeout=5)


def assert_frozen_launch(result, root, filename):
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == (
        f'{root}: compose --namespace default --engine ws://127.0.0.1:49134 --up --frozen --file {filename}'
    )


def test_026_uses_tracked_inputs(checkout, monkeypatch):
    assert_frozen_launch(launch(checkout, monkeypatch, '0.26.0'), checkout, 'worker-compose.yaml')
    assert not list(checkout.glob('.taskflow-local.*'))


@pytest.mark.parametrize("version", ["0.27.1", "0.28.0"])
def test_local_seed_only_overlays_ui_and_sandbox(checkout, monkeypatch, version):
    manifest_path = checkout / 'worker-compose.yaml'
    lock_path = checkout / 'worker-compose.lock'
    base_manifest, base_lock = manifest_path.read_text(), lock_path.read_text()
    local_manifest = checkout / f'{LOCAL}.yaml'
    local_lock = checkout / f'{LOCAL}.lock'
    if version.startswith("0.27."):
        local_manifest.write_text('stale')
        local_lock.write_text('stale')

    assert_frozen_launch(launch(checkout, monkeypatch, version), checkout, local_manifest.name)
    assert manifest_path.read_text() == base_manifest
    assert lock_path.read_text() == base_lock

    expected = yaml.safe_load(base_manifest)
    ui = expected['containers']['ui']
    ui['start_after'].append('sandbox-libkrun')
    ui['scripts'] = {'build': 'iii call sandbox::build worker=ui', 'run': 'iii call sandbox::start worker=ui'}
    expected['containers']['sandbox-libkrun']['version'] = '0.5.2'
    assert yaml.safe_load(local_manifest.read_text()) == expected

    current_lock = yaml.safe_load(local_lock.read_text())
    old_lock = yaml.safe_load(base_lock)
    sandbox = current_lock['containers'].pop('sandbox-libkrun')
    old_lock['containers'].pop('sandbox-libkrun')
    assert current_lock == old_lock
    assert sandbox['requested'] == sandbox['resolved']['version'] == '0.5.2'
    assert '/sandbox-libkrun/0.5.2/' in sandbox['resolved']['artifacts']['x86_64-unknown-linux-gnu']['url']


def test_027_refuses_to_launch_when_overlay_no_longer_applies(checkout, monkeypatch):
    lock = checkout / 'worker-compose.lock'
    lock.write_text(lock.read_text().replace('requested: 0.3.1', 'requested: 0.3.2'))
    result = launch(checkout, monkeypatch, '0.27.1')
    assert result.returncode != 0
    assert 'Cannot apply the iii 0.27 local overlay' in result.stderr
    assert 'compose --namespace' not in result.stdout
    assert not list(checkout.glob('.taskflow-local.*'))



def test_028_preserves_updated_local_pair(checkout, monkeypatch):
    manifest, lock = (checkout / f'{LOCAL}.{suffix}' for suffix in ('yaml', 'lock'))
    assert_frozen_launch(launch(checkout, monkeypatch, '0.27.1'), checkout, manifest.name)
    manifest.write_text(manifest.read_text() + '# local manifest update\n')
    lock.write_text(lock.read_text() + '# local lock update\n')
    before = manifest.read_bytes(), lock.read_bytes()
    tracked = tuple((checkout / name).read_bytes() for name in ('worker-compose.yaml', 'worker-compose.lock'))
    assert_frozen_launch(launch(checkout, monkeypatch, '0.28.0'), checkout, manifest.name)
    assert (manifest.read_bytes(), lock.read_bytes()) == before
    assert tuple((checkout / name).read_bytes() for name in ('worker-compose.yaml', 'worker-compose.lock')) == tracked


@pytest.mark.parametrize('suffix', ['yaml', 'lock'])
def test_028_rejects_incomplete_pair(checkout, monkeypatch, suffix):
    local_file = checkout / f'{LOCAL}.{suffix}'
    local_file.write_text('existing')
    result = launch(checkout, monkeypatch, '0.28.0')
    assert result.returncode != 0
    assert 'Incomplete local Compose manifest/lock pair' in result.stderr
    assert 'compose --namespace' not in result.stdout
    assert local_file.read_text() == 'existing'
