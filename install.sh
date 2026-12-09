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

if [ -L "${LAUNCHER_PATH}" ]; then
  echo "Error: refusing to overwrite symbolic link at ${LAUNCHER_PATH}" >&2
  exit 1
fi

ESCAPED_PYTHONPATH="$(printf '%q' "${REPO_DIR}/src")"
ESCAPED_PYTHON_BIN="$(printf '%q' "${PYTHON_BIN}")"
TMP_LAUNCHER="$(mktemp "${BIN_DIR}/.antigravity-quota-reset.XXXXXX")"

cat > "${TMP_LAUNCHER}" <<'EOF_HEADER'
#!/usr/bin/env bash
set -euo pipefail
EOF_HEADER
printf 'export PYTHONPATH=%s\n' "${ESCAPED_PYTHONPATH}" >> "${TMP_LAUNCHER}"
printf 'exec %s -m antigravity_quota_reset "$@"\n' "${ESCAPED_PYTHON_BIN}" >> "${TMP_LAUNCHER}"

chmod 0755 "${TMP_LAUNCHER}"
mv -f "${TMP_LAUNCHER}" "${LAUNCHER_PATH}"

"${LAUNCHER_PATH}" install --cli-path "${LAUNCHER_PATH}"
echo "Installed launcher at ${LAUNCHER_PATH}"
