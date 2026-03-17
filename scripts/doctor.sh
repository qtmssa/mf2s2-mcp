#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
FAILURES=0

check_cmd() {
  local name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    echo "[OK] command found: $name"
  else
    echo "[FAIL] command missing: $name"
    FAILURES=$((FAILURES + 1))
  fi
}

check_path() {
  local rel="$1"
  if [ -e "$ROOT_DIR/$rel" ]; then
    echo "[OK] path found: $rel"
  else
    echo "[FAIL] path missing: $rel"
    FAILURES=$((FAILURES + 1))
  fi
}

warn_env() {
  local name="$1"
  local note="$2"
  if [ -n "${!name:-}" ]; then
    echo "[OK] env present: $name"
  else
    echo "[WARN] env missing: $name ($note)"
  fi
}

echo "[INFO] mf2s2-mcp doctor"
echo "[INFO] repo: $ROOT_DIR"

check_cmd python
check_cmd uv

check_path .evn.example
check_path src/mf2s2
check_path metricflow
check_path tests/test_config.py
check_path mf2s2_inbox

warn_env MF2S2_SUPERSONIC_BASE_URL "required for serve/import against Supersonic"
warn_env MF2S2_SUPERSONIC_USERNAME "required for serve/import against Supersonic"
warn_env MF2S2_SUPERSONIC_PASSWORD "required for serve/import against Supersonic"

if [ "$FAILURES" -gt 0 ]; then
  echo "[FAIL] doctor finished with $FAILURES blocking issue(s)"
  exit 1
fi

echo "[OK] doctor passed"
