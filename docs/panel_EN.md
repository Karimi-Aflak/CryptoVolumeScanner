# Settings panel — 0.1.0

Open `panel/index.html` directly in a modern browser after extracting the archive. No server, dependencies, login, internet, API keys, or installation are required for use. Persian RTL is the initial language; switch to English LTR with the language button. Cycle auto/light/dark with the theme button. State is in memory only; reload restores defaults. Export before closing.

## Configuration
| Key | Default | Allowed |
|---|---:|---|
| `schema_version` | 1 | fixed |
| `exchange` | binance | fixed |
| `market` | spot | fixed |
| `quote_asset` | USDT | fixed |
| `timeframe` | 4h | 1h, 4h, 8h, 12h, 1d, 1w |
| `lookback` | 20 | integer 1–500 |
| `increase_threshold_pct` | 100 | number 0–100000 |
| `min_average_quote_volume` | 100000 | number 0–1000000000000 |
| `max_catchup_candles` | 120 | integer 1–500 |
| `enabled` | true | boolean |

The baseline is the N prior closed candles, excluding the target. All volumes are quote volumes in USDT. Increase +210% means 3.1×. Zero baseline never alerts. The message preview uses fixed fictional values, not actual scan results or Telegram output.

## Import, export, apply
Import a JSON file (maximum 1 MiB). Missing/extra keys and invalid types, fixed values or bounds are rejected; the previous form remains unchanged on failure. Use ASCII digits and a decimal point; standard JavaScript Number precision applies. Export creates `config.json`. Replace the repository-root configuration and commit to main. It is read on a subsequent workflow run; the panel itself does not connect to GitHub. Reset asks for confirmation and restores defaults including the schedule selector, without modifying previously exported files.

## Schedule (UTC)
| Runs per day | cron |
|---|---|
| 2 | `12 0,12 * * *` |
| 3 (default) | `12 0,8,16 * * *` |
| 6 | `12 0,4,8,12,16,20 * * *` |

Select the snippet text, copy it and replace only the `schedule` block under `on` in `.github/workflows/scanner.yml`. Preserve the other workflow settings and commit. Scheduling is not part of config.json. GitHub may delay, drop or disable scheduled runs; alerts are not instant. Catch-up evaluates missed closed candles oldest first up to the per-symbol cap; remaining backlog is eligible next run. First run evaluates only the latest eligible closed candle.

## Developer tests
Test dependencies only: Python 3.12-compatible unittest script, Playwright and Chromium. Tested with Python 3.13.5, Playwright 1.57.0, system Chromium 144.0.7559.96 on Debian Linux. From repository root (if necessary install test-only dependencies `python -m pip install playwright==1.57.0` and `python -m playwright install chromium`):

```sh
python tests/panel/test_panel.py
# Or use an existing system Chromium on Linux:
CHROMIUM_PATH=/usr/bin/chromium python tests/panel/test_panel.py
# Offline content-only mode if file navigation is blocked by environment policy:
PANEL_TEST_MODE=content CHROMIUM_PATH=/usr/bin/chromium python tests/panel/test_panel.py
```

In the isolated build container only, `PANEL_NO_SANDBOX=1` was also used. Do not disable sandboxing for normal browser use. The 9 browser tests passed in content mode (offline). Direct `file://` navigation was blocked by the build environment administrator policy, not validated. The suite defaults to actual file navigation on an unrestricted machine. When merged into the repository, the defaults test also checks root config.json if present (run before editing defaults). Test content mode does not establish file-origin compatibility. Manually open the local HTML, check file import/export, keyboard tab order, theme/language and mobile viewport on target browsers. No external service integration is claimed.
