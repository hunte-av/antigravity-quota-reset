# Security Audit Report: antigravity-quota-reset

## Audit Scope and Tools

The codebase in `src/`, `tests/`, `install.sh`, `uninstall.sh`, `install.ps1`, and `uninstall.ps1` was audited using five security workflows:
- `vibesec`: command injection, path traversal, UNC/SMB leaks, and launcher safety
- `insecure-defaults`: environment variable leakage, file permissions, and fail-open checks
- `differential-review`: cross-platform regression analysis across Linux, macOS, and Windows
- `bug-hunter`: runtime edge cases on Windows `.cmd` binaries and path handling
- `skillspector`: static security scan of `src/` and `tests/`

## Findings and Remediations

1. **HIGH (`vibesec`): Shell/command injection and UNC path handling**
   - **Location**: `install.sh`, `install.ps1`, `src/antigravity_quota_reset/config.py`, `src/antigravity_quota_reset/cron_manager.py`
   - **Fix**:
     - `install.sh` now escapes `REPO_DIR` and `PYTHON_BIN` with `printf '%q'`, rejects symlinks at the launcher path, and writes atomically via `mktemp` + `mv -f`.
     - `install.ps1` rejects quotes and control characters in paths, rejects reparse points at the launcher path, and escapes `%` as `%%` for `.cmd` execution.
     - `config.py` and `cron_manager.py` explicitly reject UNC network paths (`\\server\share` and `//server/share`), reject double quotes in scheduler paths, and escape `%` as `%%` in `schtasks /TR`.

2. **MEDIUM (`skillspector` HIGH E2 + `insecure-defaults`): Full `os.environ` forwarding on Windows**
   - **Location**: `src/antigravity_quota_reset/runner.py`
   - **Fix**: Replaced `dict(os.environ)` on Windows with an explicit allowlist (`SYSTEMROOT`, `WINDIR`, `COMSPEC`, `PATHEXT`, `APPDATA`, `LOCALAPPDATA`, `HOMEDRIVE`, `HOMEPATH`, `TEMP`, `TMP`, `USERPROFILE`, `USERNAME`, `PATH`). Sensitive environment variables are no longer passed to child processes.

3. **MEDIUM (`bug-hunter`): Windows `.cmd` binary discovery and execution check**
   - **Location**: `src/antigravity_quota_reset/config.py`, `src/antigravity_quota_reset/runner.py`, `install.ps1`
   - **Fix**: Added `agy.cmd` candidate paths (`~/.local/bin/agy.cmd`, `%APPDATA%\npm\agy.cmd`, `%LOCALAPPDATA%\Programs\Antigravity\bin\agy.cmd`) and skipped POSIX `os.X_OK` permission checks on Windows while still requiring `is_file()`.

4. **LOW (`skillspector` TM1/TM2): Test literal hygiene**
   - **Location**: `tests/test_config.py`
   - **Fix**: Replaced the `rm -rf /` test string with `; echo injected` to test identical cron-injection rejection cleanly.

## Verification

- All 23 unit and end-to-end tests in `tests/` pass (`python3 -m unittest discover -s tests -v`).
- `skillspector scan src/ --no-llm --format json` reports zero unexplained HIGH/CRITICAL issues.
- All repository files are 100% ASCII with zero non-ASCII bytes.
