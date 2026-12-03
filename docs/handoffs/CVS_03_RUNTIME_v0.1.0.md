# HANDOFF — Chat 03 Runtime & GitHub Actions

- Module/version: CVS_03_RUNTIME v0.1.0
- Shared contract: 1.0.0 (unmodified)
- Status: implementation delivered; offline acceptance passed; **integration/release not verified**.
- HQ is the sole owner of shared files, requirements pins and release approval.

## Manifest

| Path | Purpose |
|---|---|
| runtime/__init__.py | Runtime namespace |
| runtime/state.py | Strict canonical config, state schema validation and Fernet |
| runtime/git_state.py | Encrypted remote checkpoint via Git plumbing, no state checkout |
| runtime/runner.py | Scan orchestration, outbox, recipient retry, admin notices |
| scripts/generate_state_key.py | Local interactive key generator |
| main.py | Three CLI modes, environment secrets, sanitized summary |
| .github/workflows/scanner.yml | Schedule/manual dispatch, trusted default branch, SHA-pinned actions |
| tests/runtime/test_runtime.py | Offline pytest suite, synthetic scanner/notifier, local bare Git, workflow YAML |
| docs/runtime_FA.md | Persian operator guide |
| docs/runtime_EN.md | English operator guide + local terminal recovery example |
| HANDOFF.md | This report |

## Public compatibility

`python main.py --config config.json [--dry-run | --test-notification]`. Uses exactly `scanner.engine.scan(config, cursors)`, `notifier.recipients.load_recipients(raw_json)`, and `notifier.telegram.send_alert(alert, recipient, token)`, `send_issue(issue, recipient, token, recovered=...)`, `send_test(recipient, token)`. No production mock or alternate exchange. Normal returns 0 success/disabled, 1 failure, argparse errors 2. Diagnostic dry-run uses empty cursors, does not read remote or secrets; test-notification does not touch scanner or state. `Runner` permits injected scan/notifier/store/time for tests. `GitState.load()` and `.save(state)` perform encrypted persistence. `runtime.state.load_config`, `cipher`, `encrypt`, `decrypt`, `empty_state` are local helper interfaces. All state keys and outbox format follow contract; private issue-record shape described below.

## Dependencies and verified actions

Python target 3.12; stdlib and cryptography only for owned production code; real scanner/notifier dependencies provided by HQ. No extra production dependency. Tested Linux with Python 3.13.5, cryptography 46.0.4, pytest 9.0.2, Git 2.47.3, PyYAML 6.0.3 (optional test-only parser, not required for production). Python 3.12 executable unavailable; syntax verified via `ast.parse(..., feature_version=(3,12))`, not a substitute for execution. HQ should test and pin a compatible dependency lock. Action commit SHAs verified via official release pages and linked commit pages:
- actions/checkout v4.2.2 `11bd71901bbe5b1630ceea73d27597364c9af683` https://github.com/actions/checkout/releases/tag/v4.2.2
- actions/setup-python v5.6.0 `a26af69be951a213d495a4c3e4e4022e16d87065` https://github.com/actions/setup-python/releases/tag/v5.6.0
These are verified fixed releases, not a claim of latest or audited absence of vulnerabilities. Review current security advisories before final release.

## Actual tests

`python -m pytest -q tests/runtime`: **26 passed** (0.60s). Earlier initial run had one incorrect test expectation about a 24h reminder for an unresolved scope; corrected assertion to require a reminder, not recovery. All final tests passed. Python 3.12 syntax check succeeded. YAML was actually parsed with PyYAML; cron, triggers, concurrency, permissions, diagnostic secret exclusion, SHA shape checked. Local bare repository tested initial branch creation, persistence from independent fresh repository, wrong key, corrupt ciphertext, missing state file, remote failure, competing write rejection. Synthetic scanner/notifier exercised initial scan, no repeat, catch-up, checkpoint-before-send, partial delivery, recipient additions/removal, backoff, terminal suppression, crash before/after send, partial scan failure, admin coalescing/throttling/recovery, retention, invalid config and secrets, disabled/dry/test, deadline, exception. No HTTP calls by runtime (interfaces mocked, not real HTTP integration); no real secrets or real remote push. Local Git pushes are fixture-only.

Not executed: real Chat 01/02 integration (ZIPs not attached), real Binance/Telegram requests, actual GitHub runner, GitHub workflow expression execution or actionlint, actual Python 3.12 tests, load/large-backlog throughput. HQ must validate before release, including permission/ruleset behavior, access from runner region, and recovery/rollback scenarios. No guarantee of free pricing or timely cron beyond intended standard public runner.

## Security and operational decisions / limits

- Authenticated Fernet state only; no plaintext Git state or state checkout. Branch root independent; normal non-force push, strict missing/corrupt state handling. Git command output captured and suppressed. Secret env removed from Git subprocess. Key generation local-only; key must also be stored in GitHub Secret for normal runtime. Never log/share aliases, chat IDs, token or state. Public commit metadata/ciphertext sizes remain visible. Trust authorized writers; protect default branch and state against deletion/force-push. Plain non-force Git cannot detect every concurrent administrative rollback/deletion between preflight and push. Deleted branch outside run indistinguishable from fresh install; restore backup, not automatic reset. README.md permitted when loading but omitted on next changed checkpoint.
- One notifier invocation per due recipient per run; notifier-internal retries assumed. Retry backoff 60s to 24h; terminal sentinel `2**63-1` for alert deliveries, manual local reset documented. Repeated failure threshold 2 attempts. Pending retained until success or removal of recipient; no automatic deletion of failed obligations. Recent delivered retention 30 days, cursor history retained by timeframe. New recipient no historical pending. Alias must never be recycled; no chat-ID binding stored, cannot detect alias reuse independently.
- Delivery per recipient checkpoint (rather than batch) to minimize duplicate window; Git commits may grow and large backlog may require many runs. Exactly-once **not** guaranteed, demonstrated in crash test. 20-minute cooperative deadline, Git command max 45s, workflow hard stop 30 minutes; cannot preempt synchronous scanner/notifier calls, relies on their timeouts. May not finish entire backlog in one run. Active issue scopes retained until proven recovery, including old timeframe scopes; manual review may be needed. No false recovery from unscanned symbol. Global recovery conservatively requires nonzero discovery and processed counts plus no current failures. Generic admin messages on state failures may repeat each run when no durable state is available. If credentials/config invalid, some errors cannot be sent. Admin retryable failure retried per run; terminal admin suppression per streak. Coalescing by code/timeframe/status, generic symbol-null representative for multiple scopes; no per-recipient identifiers. Recovery only to admins who previously received a failure. A failure that resolves before admin delivery need not produce stale failure/recovery messages. Admin notices use INTERNAL_ERROR for aggregate delivery faults due to existing allowed codes; localized notifier may present generic error rather than detailed distinction.
- No real push or service connection done. No paid dependency, server, trading operations, telemetry or regional bypass. Dry/test jobs read-only; normal contents: write; no PR triggers. No live bot commands.

## Integration steps

Unzip only owned files into integrated repository. Keep canonical config and schema from shared pack. Use HQ requirements.txt, not generated here. Run all suites under Python 3.12; test real scan/notifier module interfaces first with controlled mocks; then authorized runner dry-run → test-notification → normal. Follow bilingual guides; HQ should add these results to PROGRESS.md and run QA. Do not upload secrets or generated key in the ZIP.

## Proposed decisions for HQ approval (no shared file changes)

Private `issues` map value shape used by this implementation: `{issue: contract_issue, active: bool, sent: {alias: last_success_ms}, recovery_pending: [alias], terminal: [alias], last_seen_ms: int}`. Normal issue key JSON array `[code,symbol,timeframe]` serialized as string; aggregate delivery key `delivery:aggregate`. This fills the unspecified runtime-private issue value structure, requires HQ approval before release per contract. No added top-level fields. Approve terminal retry sentinel semantics and private keys; consider a dedicated future delivery issue code in next contract revision for more specific localized messages, explicit scanner scope-success evidence for quicker recovery, and a durable installation marker to distinguish deleted branch from new installation. None of these proposed shared-interface changes are implemented. Keep v1 contract otherwise unchanged.
