# Antigravity Quota Reset

A safe Python 3 CLI and native scheduler that pings the official Antigravity CLI (`agy -p`) on a regular interval to start or reset your rolling quota window.

## Features

- Uses only the official `agy` binary (`agy -p` with `--effort low` and `--disable-slash-commands`).
- Cross-platform native scheduling:
  - Linux: `crontab` with `CRON_TZ` and full `PATH`
  - macOS: `launchd` LaunchAgent (`~/Library/LaunchAgents/com.antigravity.quota-reset.plist`)
  - Windows: Task Scheduler (`schtasks.exe`)
- Smart Zero-Waste Mode: skips scheduled pings if a trigger just ran or if you recently chatted in Antigravity.
- Hardened: `shell=False` everywhere, file locking (`fcntl.flock` / `msvcrt.locking`), `0o700`/`0o600` POSIX permissions, symlink rejection, and atomic writes.

## Requirements

- Python 3.9+
- Official `agy` CLI installed and signed in

## Setup

### Linux and macOS

```bash
./install.sh
```

### Windows (PowerShell)

```powershell
.\install.ps1
```

This installs the `antigravity-quota-reset` launcher in `~/.local/bin` (or `%USERPROFILE%\.local\bin`) and registers a 5-hour schedule.

## Main Commands

```bash
# Check status, schedule, and recent session state
antigravity-quota-reset status

# Run a live ping immediately (bypasses cooldown and smart-skip)
antigravity-quota-reset test --force

# Change schedule, models, or cooldown
antigravity-quota-reset config --interval-hours 6 --models gemini-4-neon-low --cooldown-minutes 30

# View recent ping history
antigravity-quota-reset history

# Remove the scheduled job (add --purge to delete config and logs)
antigravity-quota-reset uninstall
```

On Linux and macOS you can also run `./uninstall.sh`, or `.\uninstall.ps1` on Windows.

## Config Path

- Linux / macOS: `~/.config/antigravity-quota-reset/config.json`
- Windows: `%APPDATA%\antigravity-quota-reset\config.json`

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).
