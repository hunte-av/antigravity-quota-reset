# Antigravity Quota Reset

A safe, lightweight Python 3 CLI and Linux cron scheduler that triggers the official Antigravity CLI (`/home/hunte-av/.local/bin/agy -p`) on a regular schedule to start or reset your rolling quota window.

## Why This Exists

Third-party tools that call private Google Cloud Code endpoints directly often fail with HTTP `403 PERMISSION_DENIED` (UberProxy errors) or break under Linux `cron` because they rely on bare command names without a full `PATH`.

This tool solves both problems cleanly:
- It uses **only** the official, documented `/home/hunte-av/.local/bin/agy` binary (`agy -p`).
- It installs a Linux `cron` job with full absolute paths, required environment variables (`HOME`, `USER`, `LOGNAME`, `PATH`), and `CRON_TZ` support (default `Europe/Sarajevo`).
- It includes **Smart Zero-Waste Mode**: if you recently chatted in Antigravity or a trigger ran within the cooldown window, scheduled pings are skipped automatically.

## Requirements

- Linux with `cron` (`crontab`)
- Python 3.9+ (tested on Python 3.12)
- Official Antigravity CLI installed and signed in at `/home/hunte-av/.local/bin/agy`

## Quick Start

1. Install the launcher and default 5-hour cron job (`0 */5 * * *` in `Europe/Sarajevo`):

```bash
./install.sh
```

2. Run a live test ping right now:

```bash
antigravity-quota-reset test --force
```

3. Check status and recent history:

```bash
antigravity-quota-reset status
antigravity-quota-reset history
```

## Subcommands

- `status` (`--json`): Show current config, `agy` binary status, cron status, cooldown state, and recent session activity.
- `test` (`--force`, `--model <id>`, `--json`): Run a ping test. Pass `--force` to bypass cooldown and smart-skip.
- `trigger` (`--scheduled`, `--force`, `--json`): Entry point called by `cron`. Respects lockfile, cooldown, and smart-skip.
- `config`: Update settings non-interactively:
  - `--interval-hours <1-24>`
  - `--cron "<5-field expr>"`
  - `--models "<id1>,<id2>"`
  - `--cooldown-minutes <0-1440>`
  - `--smart-skip-active <true|false>`
  - `--timezone "<IANA TZ>"`
  - `--timeout-seconds <5-300>`
  - `--show` / `--json`
- `install`: Install or update the Linux `cron` job.
- `uninstall` (`--purge`): Remove the `cron` job (add `--purge` to delete saved config, state, and logs).
- `history` (`--limit <N>`, `--json`): Show recent trigger and test results.

## Security Design

- `shell=False` on all subprocess calls (`agy` and `crontab`).
- `fcntl.flock` non-blocking lockfile (`trigger.lock`) prevents overlapping cron runs.
- `0o700` directory permissions and `0o600` file permissions for config, state, lock, and logs.
- Atomic temp-file writes (`os.replace`) and symlink rejection (`O_NOFOLLOW` / `is_symlink`).
- Strict input validation on cron expressions, model IDs, timezones, and paths.
- Control character and ANSI escape sanitization on all logged output.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT License. See [LICENSE](LICENSE).
