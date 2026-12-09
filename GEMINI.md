# Project Context: antigravity-quota-reset

## Overview
- Cross-platform Python 3.9+ CLI and native scheduler for Antigravity quota reset pings across Linux, macOS, and Windows.
- Uses ONLY the official `agy` CLI (`agy -p`) and native OS schedulers (`crontab` on Linux, `launchd` on macOS, `schtasks.exe` on Windows).
- Zero third-party Python dependencies (standard library only).

## Architecture
- `src/antigravity_quota_reset/cli.py`: Argparse CLI (`status`, `test`, `trigger`, `config`, `install`, `uninstall`, `history`).
- `src/antigravity_quota_reset/config.py`: `AppConfig` dataclass, cross-platform `agy` and config path detection, strict validation, atomic config load/save.
- `src/antigravity_quota_reset/cron_manager.py`: OS-dispatched scheduler (`crontab` on Linux, `launchd` plist on macOS, `schtasks` on Windows) with dynamic `PATH` and injection checks.
- `src/antigravity_quota_reset/lock.py`: Non-blocking file lock (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows).
- `src/antigravity_quota_reset/runner.py`: Smart-skip (cooldown + `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl` mtime) and `agy -p` execution with `shell=False`.
- `src/antigravity_quota_reset/security.py`: `0o700`/`0o600` POSIX permissions, symlink checks, atomic writes, log control-char sanitization.
- `src/antigravity_quota_reset/state.py`: `state.json` and `history.jsonl` persistence.
- `install.sh` / `uninstall.sh`: Linux and macOS installer/uninstaller.
- `install.ps1` / `uninstall.ps1`: Windows PowerShell installer/uninstaller.

## Coding Standards
- 100% ASCII across all files, comments, and CLI output (zero emojis, zero non-ASCII bytes).
- Clear B1-level English documentation.
- `shell=False` everywhere, no hardcoded user paths, atomic writes, symlink rejection.
