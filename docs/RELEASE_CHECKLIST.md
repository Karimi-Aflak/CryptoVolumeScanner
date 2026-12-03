# Release checklist / وضعیت انتشار
Candidate: 1.0.0-rc.1 (2026-12-03). This is an offline-verified candidate, not an activated deployment.

## Verified locally
- Scanner, notifier, runner, offline settings panel and QA suite run together in Python 3.12.16 on Linux with the packaged direct dependency pins.
- Browser tests exercised the actual offline HTML via a file URL, including JSON import/export, Persian/English switching, desktop/mobile widths, no HTTP(S)/WS(S) requests, and duplicate-key rejection (including equivalent escaped keys). Integral JSON values such as 20.0 remain accepted in both the panel and runtime.
- The CLI integration test used a real local bare Git repository, the production scanner and Telegram formatter, and mocked Binance/Telegram transport. The dry run sent nothing and wrote no state. The first normal run produced Persian and English alerts, the second did not duplicate them, the public branch tree contained only ciphertext, and the checkpoint decrypted to the expected cursor and empty outbox. Fixture values are synthetic.
- The runtime's disabled normal mode does not load secrets, scan, write state or send pending alerts. Explicit diagnostic modes are independent. Recipients are canonicalized for duplicate detection. Recovery remains conservative and may wait for a successfully evaluated closed candle.

## Before launch
- [x] Preserve the public repository’s existing MIT license.
- [ ] Review the default branch and state branch rules, repository billing policy and the scope of GitHub's automatic token. The code only pushes to the state branch, but the normal job token itself has repository contents write permission.
- [ ] Install the three secrets through GitHub settings. Back up the state key. Do not copy real values into source, chat or logs.
- [ ] Keep normal scans disabled via config while running a hosted dry run and one test notification. Confirm Binance access without circumventing restrictions and confirm intended delivery in Telegram.
- [ ] Enable normal scans; verify one manual run, the encrypted state branch, and the first scheduled run. There may be no qualifying alert on a successful run. A crash or an ambiguous delivery can still cause duplicates; GitHub scheduling is not real-time.

این نسخه روی دادهٔ آزمایشی و Git محلی بررسی شده است. مخزن منتشر نشده، اتصال واقعی بایننس از رانر GitHub بررسی نشده و پیام واقعی تلگرام ارسال نشده است. برای راه‌اندازی، ترتیب امن تست‌ها در [راهنمای فارسی](../README_FA.md) آمده است.
