# CryptoVolumeScanner | Project specification
Contract version: 1.0.0 | Target release: 1.0.0

## Scope / محدوده
اسکنر اطلاع‌رسانی فقط‌خواندنی Binance Spot برای همه جفت‌های فعال دارای quoteAsset=USDT. برنامه نه معامله می‌کند، نه سیگنال خرید/فروش می‌دهد، نه نیاز به API key صرافی دارد. توسعه فقط در ChatGPT Web؛ سرویس‌های رایگان؛ مخزن عمومی GitHub و اجرای استاندارد Linux؛ Telegram Bot API برای دریافت پیام. زبان فارسی/English برای پنل، اعلان و خطا؛ زبان مستقل هر دریافت‌کننده. مستندات استفاده در هر دو زبان. امکان افزودن providerهای جدید در آینده، بدون پیاده‌سازی Futures در V1.

## Functional requirements
- Auto-discover all eligible pairs at every scan; no manual symbol list; no arbitrary top-N cutoff.
- Timeframe configurable: 1h, 4h, 8h, 12h, 1d, 1w. Single active timeframe in V1.
- Lookback N configurable: 1–500; default 20. Prior N contiguous CLOSED candles only, excluding target. Use quote asset volume (USDT) consistently for filter and ratio. No mixing base and quote units.
- Calculate increase = (target / mean - 1) × 100, unrounded for decision. Alert when >= configured threshold (default 100%). Mean must be > 0 and >= liquidity minimum (default 100000 USDT per candle). Zero/missing baseline: no alert, no division by zero.
- Check at most configured routine schedule (default 3 per day); process missed closed candles, oldest first; no live candle. Manual scan and explicit dry-run supported.
- First run per symbol/timeframe: latest eligible closed candle only. Subsequent runs: catch-up via persistent per-symbol cursor; no historical flood at bootstrap. Bounded catch-up default 120 target candles per symbol per run; backlog must remain eligible next run. Do not silently skip gaps or fail to report errors.
- Telegram message: pair, exchange/market, timeframe, target candle close time with UTC and local time zone, N, prior average quote volume, target quote volume, percentage increase and ratio, chart link, explicit closed candle. No trading recommendation. Error notification to admin recipients, deduplicated and recovery summary.
- Multiple authorized recipients, each language fa/en and display time zone (default Asia/Tehran for fa, UTC for en if unspecified); no subscriber self-registration or live bot commands in V1. Private data resides only in Secrets, locally ignored files, or encrypted state.
- Local/offline bilingual HTML settings editor, validates JSON; exports config and schedule snippet, no backend or secret input. Configuration applied at next run after owner commits files to main.

## Non-functional requirements
- Python 3.12; requests, cryptography, pytest only initially (plus stdlib). No paid APIs, hosting, LLM runtime, trading API, browser scraping, or third-party tracking. Pin tested deps at integration. Free standard GitHub runner only, no paid features. Timeout and rate limiting; no unbounded retry.
- Schedule UTC: default 00:12, 08:12, 16:12; preset 2/day 00:12,12:12; 6/day 00:12,04:12,08:12,12:12,16:12,20:12. GitHub may delay/drop scheduled runs or disable public workflow after inactivity. No real-time alert guarantee. Check workflow status manually if no messages for an extended period.
- No exact-once delivery guarantee from Telegram; best-effort dedup and explicit crash caveat. Persistent state encrypted; metadata of Git commits may remain public. No PII/credentials in public repo or logs.
- Source references: SOURCES.md. Regional/API accessibility must be confirmed on GitHub runner; never circumvent access restrictions. If unavailable, report error and stop rather than silently substitute another market.

## Out of scope V1
Futures, other exchanges, aggregated market volume, auto-trading, live Telegram commands, hosted panel, multi-timeframe parallel rules, paid infrastructure. Future features require HQ approval.
