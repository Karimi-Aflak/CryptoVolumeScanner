# Scanner Engine — v0.1.0

Contract: `SHARED_CONTRACT_v1.0.0`. This is a read-only Python module, not a trading bot or a standalone scheduler. HQ/runtime owns configuration validation, state, notifications and scheduling.

## Integration

```python
import json
from scanner.engine import scan

with open('config.json', encoding='utf-8') as file:
    config = json.load(file)  # runtime must validate against canonical schema
result = scan(config, {})   # actual public market HTTP; not an offline test
```

The second argument is a map of `binance:spot:SYMBOL:TIMEFRAME` to the last fully evaluated inclusive close timestamp (Unix ms). Both input objects are read-only to this module. The exact result keys are `alerts`, `cursor_updates`, `issues`, `stats`. Merge updates with the previous cursor map, do not replace the map. Commit cursor updates and corresponding queued alerts atomically before delivery. No update for an inactive symbol, a fully caught-up symbol or an unresolved first target. The returned list is sorted by close time then symbol. Event IDs are independent of settings changes other than timeframe. A disabled configuration returns empty lists/maps and zero counters without HTTP.

## Scan algorithm

- Use only HTTPS `data-api.binance.vision`; obtain one successful server time snapshot and one exchangeInfo snapshot per scan (transient request attempts may repeat). Select exact `TRADING`, `isSpotTradingAllowed == true`, `quoteAsset == USDT`. No symbol count cap. Symbol names can be Unicode; do not assume ASCII.
- Supported intervals: 1h, 4h, 8h, 12h, 1d, 1w. UTC, Monday 00:00 for weekly. Only `closeTime < serverTime` at the initial snapshot is eligible. No additional finalization margin. HTTP queries end at the last requested closed target; any valid live row accidentally returned is excluded. No local computer wall time used to classify candles.
- First run processes the latest expected closed target only. Later runs start immediately after the cursor, at most `max_catchup_candles` targets. Fetch up to N prior candles and the required targets, paging oldest-first in batches of at most 500 (API maximum 1000). A short nonempty page is not assumed to be the end. No gap is skipped. A valid contiguous prefix may be committed even if a later target fails. If a page contains malformed data, duplicate or out-of-order rows, the entire page is rejected conservatively; previously completed pages remain valid.
- The relevant fields are row indexes 0, 6, 7: opening time, inclusive closing time and quote volume. Reject malformed required fields, timestamp misalignment and invalid/non-finite/negative quote volume. The unused OHLC/base volume/trade-count fields are not validated. Decimal strings are bounded to 128 characters and plain nonnegative decimal notation as returned by the API.
- Insufficient history is accepted only for an apparent listing prefix confirmed with a separate oldest-candle query (`startTime=0`, `limit=1`, endTime at first observed opening). An existing cursor may never be skipped, even if a new listing is suspected. If no closed candle exists but an oldest-record probe confirms a still-open first candle, skip without cursor. Ambiguous empty history or internal gap produces `DATA_GAP`. Binance does not expose a definitive listing timestamp in this flow; two consistent responses are evidence, not proof against an upstream truncation affecting both queries.
- The mean uses N immediately preceding closed contiguous candles, never the target. For total S, target V, N and percent P, decide `V*N*100 >= S*(100+P)`; filter `S >= min_average_quote_volume*N`, require S > 0. Decimal cross multiplication avoids rounded division in decisions (800-digit context covers supported inputs). JSON numbers are converted with `Decimal(str(value))`. Report average, ratio, increase as plain decimal strings, up to 40 significant digits for division; recurring decimal expansions are necessarily rounded for display only. For mean 1,000,000 and target 3,100,000, increase is 210% and ratio 3.1.

## Transport and failure behavior

- `requests.Session`, no auth, no redirects, no fallback hosts, no environment proxy/credential discovery, normal TLS validation. Connect/read timeouts up to 5/10 seconds, cooperative 600-second scan deadline. Runtime should also enforce a hard process/workflow timeout; socket read timeout is not a hard end-to-end deadline (e.g. DNS or slow streaming).
- Sequential requests spaced at least 100ms, weights 1/20/2 for time/exchangeInfo/klines; local rolling weight counts plus observed `X-MBX-USED-WEIGHT-*` headers and 80% of advertised request-weight limits. Fallback before/without valid limit metadata: 1200 weight/minute nominal. Conservative cooldown may wait a full interval after high observed usage. Shared IP use can still cause rate limits.
- At most three attempts per request. Retry network/timeout/HTTP 408 and 5xx with 1s/2s backoff. Honor 429 Retry-After (seconds or HTTP date); if wait exceeds 30 seconds or remaining deadline, or attempts exhausted, halt the scan with `RATE_LIMITED`. 403, 418, 451, redirects and TLS errors halt with `ACCESS_DENIED` (no retry or alternate host). No raw response bodies/exception messages in results. Ordinary symbol failures are isolated. A global halt during a symbol adds both a symbol issue and a null-symbol scope issue; remaining symbols are not marked successful. Discovery/time failures always have null symbol and no updates. Unexpected programming exceptions propagate to runner as specified by contract.
- `BACKLOG_PENDING` is informational; resume next run, do not classify as outage. All other issue codes use the contract's sanitized English `detail`; notifier localizes known codes.

## Statistics

| Key | Meaning |
|---|---|
| symbols_discovered | Eligible symbols from discovery |
| symbols_processed | Successfully checked symbols (including no new target, or live-only new listing); also symbols with at least one evaluated target before a failure |
| candles_evaluated | Fully evaluated closed targets, including normal skips |
| alerts_found | Number of returned alerts |
| skipped_low_volume | Evaluated targets below mean liquidity minimum |
| skipped_insufficient_history | Evaluated targets with verified short listing history; additionally live-only first listing skip (no evaluated target in that case) |
| skipped_zero_mean | Evaluated targets with mean zero |
| symbols_failed | Attempted symbols with unresolved errors, not including informational backlog; may overlap processed |

Unattempted symbols after a global stop are discovered but not processed/failed. Aggregate counters cannot establish per-symbol recovery; runtime must avoid inferring success for unattempted symbols. Never advance cursors from stats alone.

## Offline tests

From the assembled repository root, with approved dependencies installed:

```sh
python -m pytest -q tests/scanner
```

All tests inject synthetic HTTP responses and a monotonic clock. No secrets or network required. See root HANDOFF for actual run evidence and remaining integration checks.

## Official sources

Reviewed 2026-12-02 (documentation only, not a live API test):
- [General REST API information](https://developers.binance.com/en/docs/products/spot/rest-api)
- [Market endpoints and kline format](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market)
- [Exchange information and server time](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/general)
