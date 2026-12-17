#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
WEBUI_OFFLINE=1 uv run --locked python - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, 'src')
from components.landing import landing_page
from fasthtml.common import to_xml
Path('styles/monsterui-classes.html').write_text(to_xml(landing_page('build-placeholder')))
PY
npx --yes tailwindcss@3.4.17 -c styles/tailwind.config.cjs -i styles/landing.css -o static/landing.css --minify
