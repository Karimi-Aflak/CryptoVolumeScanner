# HANDOFF — Chat 04
- Module / version: Offline bilingual settings panel / 0.1.0
- Shared contract version: 1.0.0
- Status: implementation complete; file-origin acceptance pending (environment restriction).

## Files
- `panel/index.html` — standalone HTML/CSS/JavaScript dashboard.
- `tests/panel/test_panel.py` — 9 automated browser test methods with multiple validation cases.
- `docs/panel_FA.md`, `docs/panel_EN.md` — user/developer guides.
- `HANDOFF.md` — this report.

## Public interface and compatibility
File picker reads canonical config JSON; download writes the same 10 required keys only, no extra keys. Four fixed values are read-only. All enum values and numeric bounds match contract 1.0.0. Separate schedule snippet matches the three UTC presets; no automatic workflow editing, no new config fields. Fixed illustrative preview plus dynamic threshold ratio; not the notifier's actual output. No backend or dependencies for panel use. Language and theme start in Persian and auto; all transient settings are held in memory.

## Executed tests
Environment: Debian Linux; Python 3.13.5, Playwright 1.57.0, Chromium 144.0.7559.96. Script is Python 3.12-compatible; that interpreter was not executed. Command from extracted root:

```sh
CHROMIUM_PATH=/usr/bin/chromium PANEL_NO_SANDBOX=1 PANEL_TEST_MODE=content python tests/panel/test_panel.py
```

9/9 test methods passed: default download, valid import/export round-trip, enum/type/bound/missing/extra/NaN/Infinity/JSON validation, rejection and injection safety, invalid form feedback, language/theme/ratio, schedule and warnings, confirmation reset, viewport/keyboard/labels. Each test ran in offline Chromium, loaded the actual HTML content and checked absence of JS page errors and HTTP(S)/WS(S) requests. Viewport widths 320/375/768/1280, both directions, checked for horizontal page overflow. Desktop and mobile screenshots rendered. A separate check against the actual supplied ZIP confirmed default export byte-for-byte identical to canonical config.json; validated it against canonical JSON schema with jsonschema and compared field order, timeframe enum and all four numeric bounds. No shared files copied or modified.

## Not executed / blockers
Direct file-origin tests attempted with `CHROMIUM_PATH=/usr/bin/chromium PANEL_NO_SANDBOX=1 python tests/panel/test_panel.py`; 9 setup errors with `net::ERR_BLOCKED_BY_ADMINISTRATOR` at file URL. Content-mode rerun passed, but direct file:// behavior still needs HQ verification on an ordinary browser. Firefox/Safari/physical mobile, screen reader and full WCAG audit not executed. No live GitHub/Binance/Telegram test, by design. No claim of live activation.

## Security and known limitations
No network code, remote assets, analytics, secret inputs or persistent storage. CSP blocks connections and forms; user-supplied error content uses textContent. File picker is local only, export uses Blob. Imports larger than 1 MiB rejected (local resource guard). JSON uses standard JavaScript binary64 Number precision: extremely precise decimals may round; duplicate keys follow JSON.parse last-value semantics. This is a known limitation for exact mathematical decimal validation; ordinary settings are covered. Browser download behavior and native number-input affordances can vary. Default sample remains intentionally fictional and fixed. Schedule selection is not imported/exported as config. The test-only browser dependency is not a runtime dependency and must not be added to production requirements.txt.

## Integration
Extract owned files into the matching repository paths; root HANDOFF is a per-module report for HQ (archive separately if merging multiple reports). Do not overwrite any shared contract, config, schema, workflow or other team's files. Run test suite with canonical config in place before user customization; perform local direct file:// smoke test. Review docs and then record status in HQ progress. No proposed contract changes.
