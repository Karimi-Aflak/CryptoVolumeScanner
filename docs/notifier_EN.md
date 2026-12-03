# Telegram notifier — v0.1.0

This standalone component sends read-only market notifications. No live commands, subscription registration, trading or paid broadcasts.

## Setup after integration

1. Create a bot via official @BotFather (`/newbot`). Keep its token private. Each private recipient must open the bot and press Start; for a group, add the bot with permission to send messages and issue a command such as `/start@YourBotUsername`.
2. In a private local interactive terminal at the repository root, run `python -m scripts.get_chat_ids`. The helper reads `TELEGRAM_BOT_TOKEN` from the environment or uses hidden input. Never put tokens on the command line, in browser URLs, source or screenshots. It prints only observed chat IDs, not usernames or message bodies. Verify recipients individually; observed chats are not automatically authorized. Do not record, redirect, share or publish output. CI and non-interactive terminals are rejected.
3. getUpdates cannot coexist with an active webhook and may conflict with another polling service. Coordinate stopping that service or removing the webhook with the owner using their secure tooling. The helper does not change webhooks or acknowledge updates with a positive offset. It reads up to 100 pending updates; older updates may expire or fill the queue.
4. Under repository Settings → Secrets and variables → Actions → New repository secret, configure `TELEGRAM_BOT_TOKEN` and `TELEGRAM_RECIPIENTS_JSON`. Dummy example:

   ```json
   [
     {"id":"recipient_a","chat_id":"123456789","language":"fa","timezone":"Asia/Tehran","admin":true},
     {"id":"recipient_b","chat_id":"-1001234567890","language":"en","timezone":"Europe/Berlin","admin":false}
   ]
   ```

   Stable unique aliases, unique signed decimal string chat IDs, fa/en languages and boolean admin are required; at least one admin. Optional timezone defaults to Asia/Tehran for fa and UTC for en. Decimal ID spellings are normalized. Never reuse an alias for a different recipient. Keep real values in Secrets; revoke/rotate any exposed token via BotFather.
5. Once Chat 03 is integrated, use `python main.py --test-notification` for an explicit live test. That CLI is not included here. Live tests require credentials and network access. Dry-run must not send.

## Behavior

Alerts contain the closed-candle status, market and pair, timeframe, UTC and local Gregorian close timestamps including UTC offsets, lookback, USDT volumes, increase (+210%) and ratio (3.1x), TradingView link and non-advice disclaimer. Persian uses Latin digits and directional isolates around Latin data. No parse mode or paid broadcast is used. Raw issue details are never rendered. Recovery uses `send_issue(..., recovered=True)`. Runtime owns admin selection, batching, deduplication, persistence and recovery confirmation.

Public results always contain `ok`, `retryable`, `code`. OK is confirmed delivery; RATE_LIMITED/NETWORK/UNKNOWN are retryable, while FORBIDDEN/INVALID_REQUEST require owner correction. UNKNOWN includes ambiguous or malformed replies.

Runtime uses only the Python standard library and system IANA timezone data (available on Ubuntu). Windows may require installed timezone data for notification formatting; any new pinned Python tzdata dependency needs HQ approval. ID discovery itself does not need timezone data.

Engineering defaults: process-wide 0.1 s minimum gap, per-private-chat 1.1 s and per-negative-chat 3.1 s; three attempts maximum, 8 s socket timeout and 15 s maximum wait per stage. A longer Retry-After returns RATE_LIMITED and blocks new attempts in the current process until cooldown expires. Runtime must enforce its own deadline and persistent retry scheduling; the exact retry delay is not exported by contract. Socket timeout is not an absolute end-to-end deadline. Pacing is process-local, not distributed. Timeouts after acceptance can produce duplicates; no exactly-once guarantee. Fixed-host HTTPS POST, certificate verification, no redirects/proxies or HTTP debug logging. Do not enable external tracing/audit loggers with secrets.

## Offline tests

From the repository root with pytest installed: `python -m pytest -q tests/notifier`. Synthetic inputs and mocked transport only.

Official references: https://core.telegram.org/bots/api, https://core.telegram.org/bots/faq, https://core.telegram.org/bots/webhooks.
