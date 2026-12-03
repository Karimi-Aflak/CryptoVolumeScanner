# Integration plan
Scope: existing PROJECT.md and CONTRACTS.md, no design changes.
1. Overlay shared contract and disjoint module directories; preserve handoffs separately.
2. Run supplied suites; diagnose any contract/interface differences with offline tests first.
3. Exercise CLI with actual modules and mocked transport; verify encrypted local Git state and no duplicate on repeat.
4. Pin dependencies, add readmes, ignore rules and offline CI; verify clean ZIP from scratch.
5. Keep live exchange, Telegram and hosted GitHub activation distinct from offline verification.
