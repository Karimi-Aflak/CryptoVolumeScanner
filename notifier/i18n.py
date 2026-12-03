"""Plain-text localized messages. No raw scanner diagnostics are rendered."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from zoneinfo import ZoneInfo

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_FRAMES = ('1h', '4h', '8h', '12h', '1d', '1w')
_ISSUES = {
    'API_UNAVAILABLE': ('Market data service unavailable', 'سرویس داده‌های بازار در دسترس نیست'),
    'RATE_LIMITED': ('Market data rate limit reached', 'محدودیت تعداد درخواست‌های داده بازار'),
    'ACCESS_DENIED': ('Market data access denied', 'دسترسی به داده‌های بازار رد شد'),
    'INVALID_DATA': ('Invalid market data', 'داده‌های بازار نامعتبر است'),
    'DATA_GAP': ('Gap in candle history', 'وقفه در تاریخچه کندل‌ها'),
    'BACKLOG_PENDING': ('Historical candles awaiting processing', 'کندل‌های تاریخی در انتظار پردازش'),
    'INTERNAL_ERROR': ('Internal scanner error', 'خطای داخلی اسکنر'),
}


def _symbol(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64 or not value.isalnum():
        raise ValueError('invalid symbol')
    return value


def _number(value, *, sign=False, grouped=False):
    if not isinstance(value, str) or len(value) > 256:
        raise ValueError('invalid decimal')
    d = Decimal(value)
    if not d.is_finite() or abs(d.adjusted()) > 100:
        raise ValueError('invalid decimal')
    # Exact decimal formatting, no scientific notation or context rounding.
    s = format(d, ',f' if grouped else 'f')
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    if d == 0:
        s = '0'
    return ('+' if sign and d >= 0 else '') + s


def _ltr(text):
    return '\u2066' + text + '\u2069'


def format_alert(alert, recipient):
    lang = recipient['language']
    symbol = _symbol(alert['symbol'])
    base, asset = _symbol(alert['base_asset']), _symbol(alert['quote_asset'])
    frame = alert['timeframe']
    if (alert['exchange'], alert['market'], asset) != ('binance', 'spot', 'USDT') or frame not in _FRAMES or symbol != base + asset:
        raise ValueError('invalid market')
    close_ms, n = alert['close_time_ms'], alert['lookback']
    if type(close_ms) is not int or type(n) is not int or not 1 <= n <= 500:
        raise ValueError('invalid candle')
    close = _EPOCH + timedelta(milliseconds=close_ms)
    local = close.astimezone(ZoneInfo(recipient['timezone']))
    utc_text = close.isoformat(sep=' ', timespec='milliseconds')
    local_text = local.isoformat(sep=' ', timespec='milliseconds')
    avg = _number(alert['average_quote_volume'], grouped=True) + ' USDT'
    vol = _number(alert['quote_volume'], grouped=True) + ' USDT'
    pct = _number(alert['increase_pct'], sign=True) + '%'
    ratio = _number(alert['volume_ratio']) + 'x'
    expected_url = 'https://www.tradingview.com/chart/?symbol=' + quote('BINANCE:' + symbol, safe='')
    if alert['chart_url'] != expected_url:
        raise ValueError('invalid chart')
    pair = f'{base}/{asset}'
    if lang == 'fa':
        lines = ['📊 هشدار افزایش حجم معاملات', '', f'جفت‌ارز: {_ltr(pair)}',
                 f'بازار: {_ltr("Binance Spot")} | تایم‌فریم: {_ltr(frame)}',
                 'وضعیت: کندل بسته‌شده', f'زمان بسته‌شدن (UTC): {_ltr(utc_text)}',
                 f'زمان محلی ({_ltr(recipient["timezone"])}): {_ltr(local_text)}', '',
                 f'تعداد کندل‌های مبنا: {_ltr(str(n))}', f'میانگین حجم مبنا: {_ltr(avg)}',
                 f'حجم کندل هدف: {_ltr(vol)}', f'درصد افزایش: {_ltr(pct)}',
                 f'نسبت حجم: {_ltr(ratio)}', '', 'نمودار TradingView:', expected_url, '',
                 'صرفاً اطلاع‌رسانی؛ توصیه معاملاتی نیست.']
    else:
        lines = ['📊 Volume increase alert', '', f'Pair: {pair}', f'Market: Binance Spot | Timeframe: {frame}',
                 'Status: Closed candle', f'Close time (UTC): {utc_text}',
                 f'Local time ({recipient["timezone"]}): {local_text}', '',
                 f'Lookback candles: {n}', f'Average quote volume: {avg}', f'Target quote volume: {vol}',
                 f'Increase: {pct}', f'Volume ratio: {ratio}', '', 'TradingView chart:', expected_url, '',
                 'Information only; not a trading recommendation.']
    return '\n'.join(lines)


def format_issue(issue, recipient, recovered=False):
    code = issue['code']
    if code not in _ISSUES or type(recovered) is not bool:
        raise ValueError('invalid issue')
    symbol = issue['symbol']
    frame = issue['timeframe']
    if frame not in _FRAMES:
        raise ValueError('invalid timeframe')
    if symbol is not None:
        symbol = _symbol(symbol)
    en, fa = _ISSUES[code]
    if recipient['language'] == 'fa':
        heading = '✅ بازیابی سرویس' if recovered else ('ℹ️ وضعیت اسکنر' if code == 'BACKLOG_PENDING' else '⚠️ خطای اسکنر')
        return '\n'.join([heading, f'مشکل برطرف‌شده: {fa}' if recovered else fa,
                          f'کد: {_ltr(code)}', f'نماد: {_ltr(symbol) if symbol else "کل بازار"}', f'تایم‌فریم: {_ltr(frame)}'])
    heading = '✅ Service recovered' if recovered else ('ℹ️ Scanner status' if code == 'BACKLOG_PENDING' else '⚠️ Scanner issue')
    return '\n'.join([heading, f'Resolved: {en}' if recovered else en, f'Code: {code}',
                      f'Symbol: {symbol or "Market-wide"}', f'Timeframe: {frame}'])


def format_test(recipient):
    if recipient['language'] == 'fa':
        return '✅ پیام آزمایشی CryptoVolumeScanner\nاین پیام فقط برای بررسی اتصال تلگرام است؛ هشدار بازار نیست.'
    return '✅ CryptoVolumeScanner test message\nThis only verifies Telegram delivery; it is not a market alert.'
