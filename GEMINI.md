# Project Context: antigravity-quota-reset

## Overview
- Standalone Python 3.12+ CLI and Linux cron scheduler for Antigravity quota reset pings.
- Uses ONLY the official `/home/hunte-av/.local/bin/agy` binary (`agy -p`) and standard Linux `cron`.
- Zero third-party Python dependencies (standard library only).

## Architecture
- `src/antigravity_quota_reset/cli.py`: Argparse CLI with subcommands `status`, `test`, `trigger`, `config`, `install`, `uninstall`, `history`.
- `src/antigravity_quota_reset/config.py`: `AppConfig` dataclass, IANA timezone detection, strict validation, atomic config load/save.
- `src/antigravity_quota_reset/cron_manager.py`: Safe `crontab -l` / `crontab -` management with `CRON_TZ`, `PATH`, and injection checks.
- `src/antigravity_quota_reset/lock.py`: Non-blocking `fcntl.flock` lockfile (`trigger.lock`).
- `src/antigravity_quota_reset/runner.py`: Smart-skip (cooldown + `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl` mtime) and `agy -p` execution with `shell=False`.
- `src/antigravity_quota_reset/security.py`: `0o700`/`0o600` enforcement, symlink checks, atomic writes, log control-char sanitization.
- `src/antigravity_quota_reset/state.py`: `state.json` and `history.jsonl` persistence.
- `tests/`: `unittest` suite covering security, config, cron manager, runner, and CLI E2E.

## Coding Standards
- 100% ASCII across all files, comments, and CLI output (zero emojis, zero non-ASCII bytes).
- Clear B1-level English documentation.
- `shell=False` everywhere, `0o700` dirs / `0o600` files, atomic writes, symlink rejection.
