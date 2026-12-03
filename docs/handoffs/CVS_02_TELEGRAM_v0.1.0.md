# HANDOFF — Chat 02 Telegram notifier

- Module / version: CVS_02_TELEGRAM v0.1.0
- Shared contract version: 1.0.0 (unchanged)
- Status: complete for component implementation and offline acceptance; live and target-version validation pending.

## Files
- `notifier/__init__.py`: exports four public functions.
- `notifier/recipients.py`: strict recipient JSON validation, timezone defaults, duplicate detection, fixed bilingual exception.
- `notifier/i18n.py`: Persian/English alert, issue/recovery and test formatting.
- `notifier/telegram.py`: TLS POST transport, safe result codes, bounded retries and pacing.
- `scripts/get_chat_ids.py`: local interactive discovery only.
- `tests/notifier/test_notifier.py`: deterministic offline unit and mocked HTTP tests.
- `docs/notifier_FA.md`, `docs/notifier_EN.md`: setup, security and operations.
- `HANDOFF.md`: this report.

## Public API
```python
from notifier.recipients import load_recipients
from notifier.telegram import send_alert, send_issue, send_test
# load_recipients(raw_json: str) -> list[dict] ; invalid input raises ValueError
# send_alert(alert: dict, recipient: dict, token: str) -> dict
# send_issue(issue: dict, recipient: dict, token: str, *, recovered: bool=False) -> dict
# send_test(recipient: dict, token: str) -> dict
```
All send results exactly `{"ok": bool, "retryable": bool, "code": str}`. OK, RATE_LIMITED, NETWORK, FORBIDDEN, INVALID_REQUEST, UNKNOWN only. Runner chooses recipients and admin routing. No dedup/state mutation. Raw detail omitted. Invalid recipient JSON raises a fixed bilingual ValueError without original exception context. Inputs not mutated. Decimal IDs normalized (e.g. +001 and 1 are duplicates); timezone defaults applied.

## Dependencies and verification
- Target Python 3.12; actual Python 3.13.5 Linux, pytest 9.0.2. No third-party runtime imports; system IANA timezone database required. The installed requests package is not used.
- `python -m pytest -q tests/notifier` → **58 passed in 0.28s**.
- `python -m compileall -q notifier scripts/get_chat_ids.py` → exit 0.
- Tests use deterministic mock monotonic time and sleep, mocked HTTP; network disabled at transport boundary. Includes both reference messages, IANA zones/defaults, malformed/duplicate JSON, negative group ID, 429/Retry-After and cooldown, 403, timeout, invalid response, safe exceptions, free-only payload, message length, issue translations/recovery, local-only helper.
- Not tested: actual Telegram delivery, real getUpdates, GitHub runner connectivity, Python 3.12 execution (not installed), cross-module integration, visual rendering on Telegram clients, Windows timezone setup. Do not infer live success from mocks.

## Security and limitations
No real secrets, credentials or recipient data in files; fixture IDs/token are synthetic. No external logs or telemetry. Fixed TLS host, no redirects, no raw response returned. Local helper only prints IDs to an interactive terminal and rejects common CI flags; this cannot prevent external terminal recording or a hostile local environment. Keep debugging, audit hooks and network traces disabled with real credentials.

Process-local serialized pacing 0.1 s global, 1.1 s private, 3.1 s negative chat. Maximum 3 attempts, socket timeout 8 s, max wait per stage 15 s. 429 delay uses max valid Retry-After header/JSON seconds; long delays return retryable RATE_LIMITED and retain process-local cooldown. No exact retry-after field is exposed because contract forbids extra result fields. Runtime must avoid immediate retry on a subsequent process and enforce a run deadline; socket inactivity timeout is not a hard total deadline. Network retries may duplicate accepted messages. Unknown response is deferred to Runtime. Group permissions and membership must be checked by owner. No network proxy support. Strict TradingView URL validation assumes contract canonical URL encoded with urllib.parse.quote. Gregorian timestamps and Latin digits are intentional. Formatting rejects pathological numeric lengths/exponents and oversized messages rather than truncating financial values. No shared files modified.

## Integration
Extract owned paths into root of CryptoVolumeScanner. Keep root HANDOFF separately as Chat 02 evidence (avoid overwriting other modules' reports). Run tests from repo root. Chat 03 supplies token and validated recipients from Secrets; call send functions for each selected recipient and checkpoint confirmed delivery as required by contract. Do not send BACKLOG_PENDING as outage unless runner policy calls for informational handling. For rate-limited/ambiguous delivery, leave pending, and for terminal failures mark for owner action. Local helper: `python -m scripts.get_chat_ids`. Docs provide both languages. HQ owns progress/requirements pinning and final release.

## Proposed changes (not implemented)
Consider optional retry-after metadata in a future versioned contract, or a shared deadline/cancellation mechanism, to improve cross-run 429 handling. No API/schema change made. Python 3.12 and real Telegram validation required before release.
