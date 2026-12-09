# Antigravity and AI CLI Quota Reset Research

## 1. Overview and Safety Rules

This report compares open-source GitHub tools for monitoring AI model quotas and running automatic wakeup pings. It also documents verified tests of the official Antigravity CLI (`/home/hunte-av/.local/bin/agy`) on this Linux host.

All recommendations in this report follow strict safety rules:
- Use only official, documented interfaces: `/home/hunte-av/.local/bin/agy` (`agy -p`, `agy models`) and standard Linux `cron` or `systemd --user`.
- Never bypass UberProxy Error 403, spoof OAuth/HTTP headers, or probe undocumented local Antigravity Language Server ports or tokens.

---

## 2. GitHub Repository Comparison

| Repository | Stars | Open Issues | License | Target | Primary Method |
| --- | ---: | ---: | --- | --- | --- |
| `skainguyen1412/antigravity-usage` | 413 | 15 | MIT | Antigravity | Local server + direct Google Cloud Code HTTP API + cron |
| `PeterJFrancoIII/Antigravity-Model-Reset-Timer` | 3 | 0 | MIT | Antigravity / LLMs | Manual target-timestamp desktop app (Django + MongoDB + PyWebView) |
| `wusimpl/AntigravityQuotaWatcher` | 2271 | 7 | MIT | Antigravity IDE | VS Code extension status bar monitor |
| `Henrik-3/AntigravityQuota` | 242 | 8 | MIT | Antigravity IDE | VS Code extension reading local language server |
| `n2ns/antigravity-panel` | 975 | 1 | Apache-2.0 | Antigravity IDE | VS Code sidebar panel (quota, trends, cache cleanup) |
| `thevibeworks/claude-quota-scheduler` | 1 | 0 | MIT | Claude Code | GitHub Actions cron calling official Claude action |
| `anniebuildz/freshquota` | 61 | 3 | MIT | Claude Code | macOS `launchd` + `pmset` wake + Claude CLI |
| `zugnishtois/claude-code-refresh` | 1 | 0 | None | Claude Code | Node.js web dashboard + scheduled `claude -p hi` |

---

## 3. Detailed Repository Findings

### 3.1 `skainguyen1412/antigravity-usage` (413 stars, 15 open issues)
- **What it does:** Node.js CLI to check Antigravity quota and schedule auto-wakeup triggers via `cron` on Linux/macOS.
- **User issues and comments:**
  - Users report outdated/missing model names (Issues #15, #16, #19, #22), inaccurate 20% step percentages (#17, #18), and buggy quota-reset detection (#8).
  - Issue #14 asks if users will get banned; the maintainer notes local API checks are safe, while heavy remote API calls carry risk.
- **Why `wakeup` hits UberProxy Error 403:**
  - In `src/google/cloudcode.ts`, `CloudCodeClient` sends direct HTTP `POST` requests to `https://cloudcode-pa.googleapis.com` and `https://daily-cloudcode-pa.sandbox.googleapis.com` with `User-Agent: antigravity` and an OAuth Bearer token.
  - Google's edge proxy (UberProxy) rejects unauthorized third-party HTTP clients calling internal Cloud Code endpoints with HTTP `403 PERMISSION_DENIED`. The CLI catches 401/403 and throws `Authentication failed. Please run: antigravity-usage login`.
- **The bare `antigravity-usage` cron PATH bug:**
  - In `src/wakeup/cron-installer.ts`, `installCronJob` writes the bare command `antigravity-usage wakeup trigger --scheduled` instead of an absolute binary path.
  - It also skips adding `PATH=` if the user's crontab already has any `PATH=` line, and its `getBinDirectories()` helper calls `npm bin -g`, which fails in npm v9+ because that command was removed. Under cron's minimal environment, `antigravity-usage` often fails with `command not found`.
- **Pros:** Supports multi-account tables and cron setup out of the box.
- **Cons:** Calls unofficial remote endpoints (403 risk), hardcoded model lists fall behind, and cron PATH handling is fragile.

### 3.2 `PeterJFrancoIII/Antigravity-Model-Reset-Timer` (3 stars, 0 open issues)
- **What it does:** Cross-platform desktop timer using Python, Django, MongoDB (Djongo), and PyWebView. Stores future UTC reset timestamps instead of running background polling loops.
- **Pros:** Zero background CPU polling; persists across reboots.
- **Cons:** Heavy stack (requires MongoDB), no automatic API quota reading or CLI wakeup yet (listed as future contributor goals).

### 3.3 `wusimpl/AntigravityQuotaWatcher` (2271 stars, 7 open issues)
- **What it does:** Popular VS Code / Antigravity extension that shows remaining model quota in the editor status bar.
- **User issues and comments:**
  - README warning and Issue #50 note that quota can appear stuck (e.g., at 100% or 40%) because the backend updates in 20% steps (100% -> 80% -> 60%).
  - Issues #43, #49, #53, #55 show ongoing maintenance needed for new Antigravity versions and model names.
- **Pros:** Very popular, clean status bar integration, desktop companion app available.
- **Cons:** Monitor-only (no auto-wakeup); depends on IDE being open or internal endpoints.

### 3.4 `Henrik-3/AntigravityQuota` (242 stars, 8 open issues)
- **What it does:** Lightweight VS Code extension (AGQ) that detects the local Antigravity language server process and displays status bar indicators and reset countdowns.
- **User issues and comments:**
  - Issue #6 confirms it requires the Antigravity IDE/language server running locally; it cannot check quota when Antigravity is closed.
  - Issues #16 and #20 deal with cross-platform process detection edge cases.
- **Pros:** Simple status bar UI, pinned models, reset time display.
- **Cons:** Monitor-only; requires local IDE process; no scheduled wakeup.

### 3.5 `n2ns/antigravity-panel` (975 stars, 1 open issue)
- **What it does:** Feature-rich Antigravity IDE sidebar extension with quota pools, 14-day usage trends, context window warnings, and Brain/Code Tracker cache cleanup.
- **User issues and comments:**
  - Issue #237 reports Brain and Code Tracker panels remaining empty in some VS Code setups.
- **Pros:** Very complete UI for IDE users, tracks weekly limits and burn rate, active maintenance.
- **Cons:** Monitor and cache manager only; no headless CLI wakeup scheduler.

### 3.6 `thevibeworks/claude-quota-scheduler` (1 star, 0 open issues)
- **What it does:** GitHub Actions workflow (`on.schedule` cron) that runs ghost pings using `CLAUDE_CODE_OAUTH_TOKEN` to start Claude's 5-hour rolling window before work begins.
- **Pros:** No local machine required; simple YAML config.
- **Cons:** Claude Code only; requires storing OAuth tokens in GitHub Secrets; GitHub Actions cron can have scheduling delays.

### 3.7 `anniebuildz/freshquota` (61 stars, 3 open issues)
- **What it does:** macOS CLI that analyzes local Claude usage history, picks an optimal anchor time, and uses `launchd` + `pmset` to wake a sleeping Mac and ping Claude CLI.
- **User issues and comments:**
  - Issues #1, #2, #3 highlight real-world scheduler pitfalls: `launchd` missing `PATH` for `node`, stdin pipe hangs in `claude`, and `sudo pmset` failing without a TTY after the first run.
- **Pros:** Smart anchor-time idea; uses official CLI.
- **Cons:** macOS-only; Claude Code only; `pmset` requires sudo/TTY.

### 3.8 `zugnishtois/claude-code-refresh` (1 star, 0 open issues)
- **What it does:** Local or Dockerized Node.js web app that runs `claude -p hi` on a fixed interval or specific times of day, with a countdown dashboard and ping history.
- **Pros:** Clean pattern: schedules the official CLI (`claude -p`) rather than calling private HTTP APIs; easy Docker/local setup.
- **Cons:** Claude Code only; requires keeping a Node.js server or container running.

---

## 4. Verified `agy` CLI Behavior on This Host

All tests below were run on 2026-12-09 using the official binary `/home/hunte-av/.local/bin/agy`.

### 4.1 Supported Model IDs (`agy models`)
Running `/home/hunte-av/.local/bin/agy models` returned these exact 17 model IDs:
- `gemini-4-neon-high`
- `gemini-4-neon-xhigh`
- `gemini-4-neon-medium`
- `gemini-4-neon-low`
- `gemini-4-carbon-medium`
- `gemini-4-carbon-high`
- `gemini-4-carbon-low`
- `gemini-4-hydrogen-high`
- `gemini-4-hydrogen-xhigh`
- `gemini-4-hydrogen-medium`
- `gemini-4-hydrogen-low`
- `claude-opus-5-5-low`
- `claude-opus-5-5-medium`
- `claude-opus-5-5-high`
- `claude-sonnet-5-5-low`
- `claude-sonnet-5-5-medium`
- `claude-sonnet-5-5-high`

### 4.2 Minimal Non-Interactive Ping (`agy -p`)
Tested command:
```bash
/home/hunte-av/.local/bin/agy -p "Reply with only the word OK" --effort low --disable-slash-commands --print-timeout 60s
```
- **Result:** Exit code `0`, output `OK` (duration: ~14s on first run, ~5.6s on subsequent run with `--model gemini-4-neon-low`).
- **Useful flags from `agy --help`:**
  - `-p` / `--print`: Run a single prompt non-interactively and print the response.
  - `--model <id>`: Select a specific model ID from `agy models`.
  - `--effort <level>`: Reasoning effort (`low|medium|high|xhigh|max`). Use `low` for wakeup pings.
  - `--disable-slash-commands`: Disable slash command and skill expansion in print mode.
  - `--print-timeout <duration>`: Time limit for print mode (e.g., `60s`).
  - `--output-format <format>`: `text` (default), `json`, or `stream-json`. With `json`, output includes `status`, `response`, `duration_seconds`, and `usage`.

### 4.3 Cron Environment Verification
Tested `agy models` and `agy -p` inside a stripped cron-like environment using `env -i`:
```bash
env -i \
  HOME="$HOME" \
  USER="$USER" \
  LOGNAME="$USER" \
  PATH="/home/hunte-av/.local/bin:/home/hunte-av/.gemini/antigravity/node/bin:/usr/local/bin:/usr/bin:/bin" \
  /home/hunte-av/.local/bin/agy -p "Reply with only the word OK" --model gemini-4-neon-low --effort low --disable-slash-commands --print-timeout 60s
```
- **Result:** Exit code `0`, output `OK`.
- **Keyring / D-Bus variables:** `XDG_RUNTIME_DIR` (`/run/user/1000`) and `DBUS_SESSION_BUS_ADDRESS` (`unix:path=/run/user/1000/bus`) were omitted in the `env -i` test and were **not** required for `agy models` or `agy -p` on this host.
- **Recommendation for cron / systemd --user:**
  - Always invoke `/home/hunte-av/.local/bin/agy` by its full absolute path.
  - Always set `HOME`, `USER`, `LOGNAME`, and `PATH=/home/hunte-av/.local/bin:/home/hunte-av/.gemini/antigravity/node/bin:/usr/local/bin:/usr/bin:/bin` explicitly in the cron wrapper script or crontab.
  - Use `--effort low --disable-slash-commands --print-timeout 60s` to keep wakeup pings fast, minimal, and safe from hanging.
