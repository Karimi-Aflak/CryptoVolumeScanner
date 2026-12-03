# Architecture v1.0.0

```
CryptoVolumeScanner/
  config.json                    # HQ owns canonical config
  config.schema.json             # HQ owns schema
  requirements.txt               # HQ integration pins versions
  scanner/__init__.py            # Chat 01
  scanner/binance.py
  scanner/engine.py
  notifier/__init__.py           # Chat 02
  notifier/telegram.py
  notifier/i18n.py
  notifier/recipients.py
  scripts/get_chat_ids.py        # Chat 02 local-only discovery
  runtime/__init__.py            # Chat 03
  runtime/state.py
  runtime/runner.py
  runtime/git_state.py
  scripts/generate_state_key.py  # Chat 03 local only
  main.py                       # Chat 03 CLI
  .github/workflows/scanner.yml # Chat 03
  panel/index.html              # Chat 04 (self-contained)
  tests/scanner/                # Chat 01
  tests/notifier/               # Chat 02
  tests/runtime/                # Chat 03
  tests/panel/                  # Chat 04
  tests/qa/                     # Chat 05
  docs/                         # component-named docs; HQ final README
```

## Flow
`main` loads/validates config and secrets -> obtains state -> `scanner.engine.scan(config, cursors)` -> atomically checkpoints updated cursors AND queued alerts -> `notifier` sends queued items -> records success per recipient and checkpoints -> admin error/recovery notifications. A successful scan without alerts still advances valid cursors. A partial failure does not invalidate successfully processed symbols or advance failed ones. Error notifications do not depend on state being available (best effort, sanitized).

## Persistence decision
Separate public Git branch `scanner-state` contains only `state.enc` (Fernet authenticated encryption using owner-held STATE_ENCRYPTION_KEY) plus optional non-sensitive README. No plaintext state, chat IDs, aliases, event payloads, or credentials in branch/logs/artifacts/caches. Commit messages generic and use github-actions bot identity. State contains cursors, pending deliveries, error streaks and bounded retention. GitHub `GITHUB_TOKEN` may write only in trusted scanner workflow; no PR trigger with secrets. Standard Ubuntu hosted runner; `concurrency` single group, cancel-in-progress false; workflow dispatch limited to authorized writers. Use explicit branch checkout/push, never push to main. Bootstrap only on confirmed absent state; decryption/corruption/network failure fail closed, never reset automatically. Commit/checkpoint before sending and after acknowledged sends, with bounded batch strategy documented; avoid excessive Git commits, but accept possible duplicates if Telegram accepts then process dies before commit. No guarantee of exact-once. Branch can grow; document manual maintenance without losing state. Do not expose raw API/Telegram URLs containing tokens or response bodies.

## Scheduling
Cron in scanner.yml is authoritative; config.json has no schedule field. Panel exports separate snippet and instructions. Default `12 0,8,16 * * *` UTC. GitHub runs on default branch. Each run has deadline/timeouts; missed scans caught up later. Dry-run never sends Telegram or changes remote state. `--test-notification` explicit and separate; can send only a test message and never advance state.

## Module isolation
Only own paths in deliverable; shared contracts/config are input and must not be modified. Cross-module dependency only through CONTRACTS.md. All test suites use synthetic fixtures/mocks unless explicit opt-in integration test.
