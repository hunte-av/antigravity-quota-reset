#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="$(command -v python3 || true)"
LAUNCHER_PATH="${HOME}/.local/bin/antigravity-quota-reset"

if [ -x "${LAUNCHER_PATH}" ]; then
  "${LAUNCHER_PATH}" uninstall "$@"
  rm -f "${LAUNCHER_PATH}"
  echo "Removed launcher at ${LAUNCHER_PATH}"
elif [ -n "${PYTHON_BIN}" ]; then
  PYTHONPATH="${REPO_DIR}/src" "${PYTHON_BIN}" -m antigravity_quota_reset uninstall "$@"
else
  echo "Error: neither launcher nor python3 found." >&2
  exit 1
fi
