#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="$(command -v python3 || true)"
AGY_BIN="$(command -v agy || echo "${HOME}/.local/bin/agy")"
BIN_DIR="${HOME}/.local/bin"
LAUNCHER_PATH="${BIN_DIR}/antigravity-quota-reset"

if [ -z "${PYTHON_BIN}" ]; then
  echo "Error: python3 is required but not found." >&2
  exit 1
fi

if [ ! -x "${AGY_BIN}" ]; then
  echo "Error: official agy binary not found or not executable at ${AGY_BIN}" >&2
  exit 1
fi

mkdir -p "${BIN_DIR}"

cat > "${LAUNCHER_PATH}" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="${REPO_DIR}/src"
exec "${PYTHON_BIN}" -m antigravity_quota_reset "\$@"
EOF

chmod 0755 "${LAUNCHER_PATH}"

"${LAUNCHER_PATH}" install --cli-path "${LAUNCHER_PATH}"
echo "Installed launcher at ${LAUNCHER_PATH}"
