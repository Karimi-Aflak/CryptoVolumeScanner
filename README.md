# CryptoVolumeScanner

[راهنمای فارسی](README_FA.md) · [Verification and release gates](docs/RELEASE_CHECKLIST.md)

Read-only volume alerts for active **Binance Spot / USDT** pairs, based on closed candles. It does not trade, require a Binance account or API key, or make buy/sell recommendations. Telegram alerts and the offline settings panel support English and Persian.

The default looks at four-hour candles. It compares each target's USDT quote volume with the **previous 20** closed candles, excluding the target. An alert requires at least a 100% increase (2×) and an average of at least 100,000 USDT. The workflow defaults to 00:12, 08:12 and 16:12 UTC; alerts can be delayed. The first run starts with the latest closed candle, then subsequent runs catch up using encrypted checkpoints.

## Run locally

Requires Python 3.12. Open `panel/index.html` in a browser to edit and export `config.json`. The panel does not store or accept credentials or update GitHub automatically.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py --dry-run  # contacts public Binance API; never sends or writes state
```

For offline testing, install `requirements-dev.txt` instead, run `python -m playwright install chromium`, then `python -m pytest -q`. See [the panel guide](docs/panel_EN.md) for using an existing Chromium. Normal automation is targeted at Linux GitHub runners.

## Deploy on GitHub

1. Before uploading, set `enabled` to `false` in `config.json` until diagnostics pass. Put the **contents** of this folder on the default branch, including the hidden `.github` directory. Do not initialize `scanner-state` yourself.
2. Create your bot in Telegram via BotFather. Each intended recipient must start it. Use [the notifier guide](docs/notifier_EN.md) to get chat IDs in a trusted local terminal. Recipients are a JSON array with `id`, `chat_id` (string), `language` (`fa`/`en`), `admin` (boolean), and optional `timezone`. At least one recipient must be an admin.
3. On a trusted local terminal run `python scripts/generate_state_key.py` and securely back up the key. Go to **Settings → Secrets and variables → Actions** and add `TELEGRAM_BOT_TOKEN`, `TELEGRAM_RECIPIENTS_JSON` and `STATE_ENCRYPTION_KEY`. Never enter real values in repo files, issues, or chat.
4. In **Actions → Crypto Volume Scanner → Run workflow**, select the default branch and run **dry-run**, then **test-notification**. Check the first result and confirm recipients received the second. Neither run updates state. If Binance access is restricted, stop rather than work around it.
5. Protect the default branch, and prevent deletion/force-push of `scanner-state` while allowing the workflow's non-force updates. Once diagnostics pass, set `enabled` to `true`, run **normal** and confirm the successful run creates or updates `scanner-state` with only `state.enc`. Do not upload decrypted state. A normal run needn't generate an alert if no candle qualifies.

The workflow's normal job needs repository contents write permission; this token is not intrinsically limited to the state branch. See [runtime setup and recovery](docs/runtime_EN.md), including branch protection, backups, and the rare duplicate possible after an ambiguous send or crash. Hosted execution hasn't been verified for this package.
