#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $0 [patch|minor|major]" >&2
  exit 1
}

BUMP="${1:-patch}"
case "$BUMP" in
  patch|minor|major) ;;
  *) usage ;;
esac

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PYTHON=python3
if ! command -v python3 >/dev/null 2>&1; then
  PYTHON=python
fi

"$PYTHON" - "$ROOT_DIR" "$BUMP" <<'PY'
import json
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])
bump = sys.argv[2]

pyproject = root / "backend/pyproject.toml"
text = pyproject.read_text()
m = re.search(r'^version\s*=\s*"(\d+)\.(\d+)\.(\d+)"\s*$', text, re.MULTILINE)
if not m:
    raise SystemExit("version not found in backend/pyproject.toml")
major, minor, patch = map(int, m.groups())
if bump == "patch":
    patch += 1
elif bump == "minor":
    minor += 1
    patch = 0
else:
    major += 1
    minor = 0
    patch = 0
new = f"{major}.{minor}.{patch}"
old = m.group(0)
new_line = f'version = "{new}"'

def replace_once(path: pathlib.Path, pattern: str, repl: str, flags=0):
    s = path.read_text()
    s2, n = re.subn(pattern, repl, s, count=1, flags=flags)
    if n == 0:
        raise SystemExit(f"pattern not found in {path}")
    path.write_text(s2)

# backend/pyproject.toml
replace_once(pyproject, r'^version\s*=\s*"\d+\.\d+\.\d+"\s*$', new_line, flags=re.MULTILINE)

# backend/uv.lock (local package entry only)
uv_lock = root / "backend/uv.lock"
if uv_lock.exists():
    s = uv_lock.read_text()
    pat = r'(\[\[package\]\]\nname = "fooglemaps-server"\nversion = ")(\d+\.\d+\.\d+)(")'
    s2, n = re.subn(pat, rf'\g<1>{new}\g<3>', s, count=1)
    if n == 0:
        raise SystemExit("fooglemaps-server version not found in backend/uv.lock")
    uv_lock.write_text(s2)

# frontend/telepromos/package.json
pkg = root / "frontend/telepromos/package.json"
pkg_data = json.loads(pkg.read_text())
pkg_data["version"] = new
pkg.write_text(json.dumps(pkg_data, indent=2) + "\n")

# frontend/telepromos/package-lock.json
lock = root / "frontend/telepromos/package-lock.json"
if lock.exists():
    lock_data = json.loads(lock.read_text())
    lock_data["version"] = new
    if "" in lock_data.get("packages", {}):
        lock_data["packages"][""]["version"] = new
    lock.write_text(json.dumps(lock_data, indent=2) + "\n")

# app version strings
replace_once(
    root / "backend/telepromos/main.py",
    r'(version=")(\d+\.\d+\.\d+)(")',
    rf'\g<1>{new}\g<3>',
)
replace_once(
    root / "frontend/telepromos/src/pages/MePage.jsx",
    r'(Mini App v)(\d+\.\d+\.\d+)',
    rf'\g<1>{new}',
)

print(new)
PY
