# QA_REPORT — CryptoVolumeScanner
Module: Chat 05 | v0.1.0 | Contract 1.0.0 | 2026-12-02

## Verdict
**FAIL — release not approved (evidence missing).** Static document review completed; integrated production ZIP absent. This is a release gate failure, not a finding that production code is defective. No production code, workflow, Git state history, deployment or live service tested. No production changes made.

## Evidence and actual tests
Input: SHARED_CONTRACT_v1.0.0(4).zip (9 documents/config files), 05_QA_SECURITY.md. Read AGENTS, PROJECT, ARCHITECTURE, CONTRACTS, PROGRESS, HANDOFF_TEMPLATE, SOURCES, config and schema in full. No integrated source in archive.

Environment: Linux, Python 3.13.5, pytest 9.0.2. Target Python 3.12 not tested. No external API calls, tokens, state or secrets used.

| Command | Actual result | Scope |
|---|---|---|
| `unzip -t SHARED_CONTRACT_v1.0.0(4).zip` | PASS, 9 entries | ZIP integrity |
| `CVS_CONTRACT_ROOT=/tmp/cvs_contract python -m pytest -q /tmp/cvsqa/tests/qa/test_contract_documents.py -p no:cacheprovider` | 13 passed in 0.06s | defaults, required keys, constants, timeframe, bounds, boolean, exclusion of schedule/secrets from config |
| `python -m compileall -q /tmp/cvsqa/tests/qa` | exit 0 | syntax only, including deferred tests |
| `python -m pytest -q tests/qa/test_integration_scanner.py tests/qa/test_integration_recipients.py` | NOT RUN | 22 planned cases; source absent |
| `python -m pytest -q` | NOT RUN | integrated source and other suites absent |
| Live standard GitHub runner / real Telegram | NOT RUN | owner-controlled release gate |

Document tests inspect schema fields; they do not prove schema validator, panel, runner or scanner behavior. Deferred scanner fixture assumes requests Session.request transport, synthetic data and mocked HTTP; adapt fixture to actual transport if necessary, not expected outcomes. Syntax check is not execution. No runtime dependency compatibility verified. External official references in SOURCES.md were not reverified in this static review.

## Static findings
Severity denotes risk/release impact, not an observed production vulnerability. Reproduce by reading cited lines.

| ID | Severity | Evidence | Finding and action |
|---|---|---|---|
| QA-001 | BLOCKER | 05_QA_SECURITY.md:2, CONTRACTS.md:41–42 | Integrated ZIP missing. Supply exact HQ candidate and dependency pins. No release without actual tests. |
| QA-002 | HIGH | config.schema.json:17, CONTRACTS.md:34–36, PROJECT.md:12 | `enabled=false` behavior unspecified (drain pending? load secrets/state? scan?). HQ must define safe disabled policy; verify normal and explicit test modes. |
| QA-003 | HIGH | CONTRACTS.md:8,20,36 | Recovery requires confirmed success for affected scope; scan output has aggregate stats and cursor updates but no explicit per-symbol successful-check list when no target is evaluated. Do not infer success from absence of issue; conservative recovery or HQ versioned field. |
| QA-004 | HIGH | ARCHITECTURE.md:36 | Writing only state branch is a workflow discipline, not necessarily a branch-scoped token permission. Review actual workflow, branch protection, action pinning and state-only push. |
| QA-005 | MEDIUM | CONTRACTS.md:23–27 | Signed decimal chat IDs may have multiple spellings if accepted (e.g. 123 vs 00123). Define canonical form or compare canonical numeric values to prevent duplicated recipients. |
| QA-006 | MEDIUM | CONTRACTS.md:3, config.schema.json:8,13,16; CONTRACTS.md:39 | JSON Schema treats integral numbers like 20.0 as integers. Cross-language validators may diverge; define parity for integral numeric values, duplicate keys and nonfinite inputs. |
| QA-007 | HIGH | PROJECT.md:19–22, ARCHITECTURE.md:36–39, SOURCES.md:12 | Live access, free runner, permissions, dependency pins, scheduling and service terms unverified. Confirm official references and controlled deployment before release. |


## Design observations (not implementation passes)
- Quote-volume, target exclusion, inclusive threshold, closed candle and UTC weekly boundaries explicitly required. Catch-up cursor, no skip on unresolved gap, and bootstrap rule present.
- Authenticated encrypted state, fail-closed on missing key/corruption/conflict, outbox atomic checkpoint before send, per-recipient tracking, bounded retries and ambiguous-delivery caveat explicitly required.
- No trading endpoints, paid runtime services, telemetry or secret panel inputs by design; public state branch metadata remains visible. Actual code/history checks still required.
- Schedule belongs to workflow, not config. Default cron 12 0,8,16 * * * UTC. Actual scheduling cannot be guaranteed by static docs.

## Pending acceptance matrix (none executed)
| Area | Synthetic test / reproduction | Expected |
|---|---|---|
| Scanner | prior [100,100], target 200, threshold 100; target 199.999 | first alerts +100%, ratio 2; second does not |
| Scanner | base volume constant, quote volume varied; mean zero; mean 49 vs minimum 50 | quote metric only, zero/low baseline skipped, no division by zero |
| Scanner | future/live large volume; server time equals closeTime; Monday UTC weeks | exclude live/equal close, proper UTC weekly alignment |
| Scanner | lookback 500 + catch-up 500 + live; >1000 rows | pagination <=1000, no duplicates/gaps |
| Scanner | missing candle, invalid/NaN/negative volume, malformed ordering | issue; no cursor beyond unresolved target |
| Scanner | fresh symbol insufficient genuine listing history vs transient gap | skip only confirmed listing insufficiency; do not skip transient gap |
| Scanner | two symbols, one request fails; inactive/reactivated pair | good symbol advances, failed does not; inactive cursor preserved |
| Scanner | 429 Retry-After, 418 ban/403/451, timeout | bounded waits/retries; stop prohibited access; sanitized issue |
| Catch-up | existing cursor, backlog exceeds cap, delayed schedule, repeat run | oldest first, remaining backlog persists, no flood at bootstrap |
| Recipients | two users, no admin, duplicate aliases/chat IDs, bad language/timezone | defaults correct, invalid recipients rejected |
| Notifier | mocked success/429/network/403/invalid response | exact sanitized result, no token/chat ID/raw response; bounded pacing |
| Localization | FA and EN, UTC and Asia/Tehran, all alert fields, issue and recovery | correct meaning/time/ratio, no trading recommendation |
| Runtime | cursor+outbox checkpoint fails before send | no delivery before durable write |
| Runtime | success to A, failure to B, restart | only B remains pending after durable acknowledgement |
| Runtime | kill after remote accept before checkpoint | possible duplicate documented; never silently lose pending event |
| Runtime | remove/add recipient, terminal failure, retention expiry | removed pending cleared, new user future-only, terminal not retried blindly, 30-day delivered metadata |
| Runtime | first outage, repeat <24h, repeat >=24h, recovery, failed admin send | dedup/coalesce, retry admin, recovery only on confirmed scope |
| State | wrong/lost key, corrupt ciphertext, git network error/conflict | no reset, overwrite or send; nonzero exit; sanitized admin where possible |
| State | confirmed absent branch vs inaccessible branch; inspect history | bootstrap only confirmed absence; no plaintext PII in files/commits/logs |
| CLI | invalid/missing config and secrets; dry-run; test-notification | no scan on invalid normal inputs; no notification/writes on dry-run; test only no scanner state |
| Panel | import/export valid defaults and boundaries, unknown key/type/range, malicious HTML, RTL/LTR | schema parity, no injection, no external traffic, safe export, cron separate |
| Workflow | inspect YAML, trigger events, permissions, concurrency, shell input, action/dependency versions | trusted events, least privilege, cancel false, no unsafe interpolation, explicit branch push |
| Security | tracebacks, command output, raw URLs, state history, git log, public artifact/cache | no sensitive values; no paid or telemetry/trading endpoints |
| Deployment | standard runner, public data request, owner-controlled test notification, schedule | verified access without bypass, actual success, free plan constraints understood |

## Required release gates
1. HQ provide integrated candidate including production files, config/schema, workflow, all test suites, pinned requirements and handoffs.
2. Resolve high-priority specification ambiguities or document approved conservative behavior. No interface changes without HQ version decision.
3. Run offline suites on Python 3.12 with actual pinned dependencies, independent tests, fault-injection and static security review; record exact commands/results. Browser config round-trip and Git branch history inspection required.
4. Owner safely installs secrets, verifies GitHub permissions, real runner Binance accessibility, explicit Telegram test and remote state behavior without disclosing credentials. Verify scheduling/cost constraints. Do not bypass regional restrictions. Live gate pending until evidence exists.
5. Release only after no blocking security/correctness findings remain and HQ approves final QA verdict.
