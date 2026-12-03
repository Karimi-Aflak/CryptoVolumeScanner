"""Contract 1.0.0: contiguous, closed-candle quote-volume scanner."""
from collections import deque
from decimal import Decimal, InvalidOperation, localcontext
import re
from urllib.parse import quote

from .binance import BinanceClient, MarketError, invalid

HOUR = 3_600_000
INTERVALS = {'1h': HOUR, '4h': 4*HOUR, '8h': 8*HOUR, '12h': 12*HOUR,
             '1d': 24*HOUR, '1w': 168*HOUR}
WEEK_ANCHOR = 4*24*HOUR  # Monday 1970-01-05 00:00 UTC.
PAGE_SIZE = 500
STAT_KEYS = ('symbols_discovered', 'symbols_processed', 'candles_evaluated',
             'alerts_found', 'skipped_low_volume', 'skipped_insufficient_history',
             'skipped_zero_mean', 'symbols_failed')


def _issue(code, symbol, frame, retryable, detail):
    return dict(code=code, symbol=symbol, timeframe=frame, retryable=retryable, detail=detail)


def _gap():
    return MarketError('DATA_GAP', 'required candle history is missing')


def _boundary(now, frame):
    step = INTERVALS[frame]
    anchor = WEEK_ANCHOR if frame == '1w' else 0
    return ((now-anchor)//step)*step + anchor


def _symbols(info):
    result = []
    seen = set()
    for row in info['symbols']:
        if not isinstance(row, dict):
            raise invalid('invalid symbol metadata')
        name, base, quote_asset = (row.get(k) for k in ('symbol', 'baseAsset', 'quoteAsset'))
        if (not all(isinstance(s, str) and 0 < len(s) <= 128 and s.isprintable() and
                    not any(c.isspace() or c == ':' for c in s)
                    for s in (name, base, quote_asset)) or name in seen or
                not isinstance(row.get('status'), str) or type(row.get('isSpotTradingAllowed')) is not bool):
            raise invalid('invalid or duplicate symbol metadata')
        seen.add(name)
        if row['status'] == 'TRADING' and row['isSpotTradingAllowed'] and quote_asset == 'USDT':
            result.append((name, base))
    return sorted(result)


def _row(row, frame):
    if not isinstance(row, list) or len(row) < 8:
        raise invalid('incomplete candle row')
    start, close, raw = row[0], row[6], row[7]
    if (type(start) is not int or type(close) is not int or start < 0 or
            _boundary(start, frame) != start or close != start+INTERVALS[frame]-1):
        raise invalid('invalid candle timestamps')
    # Binance quote volume is a plain decimal string. Reject unreasonable sizes.
    if not isinstance(raw, str) or len(raw) > 128 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', raw):
        raise invalid('invalid quote volume')
    try:
        volume = Decimal(raw)
    except InvalidOperation:
        raise invalid('invalid quote volume') from None
    if not volume.is_finite() or volume < 0:
        raise invalid('invalid quote volume')
    return start, close, volume


def _page(raw, frame, start, end, now):
    """Reject whole malformed page, but allow a valid contiguous prefix before a gap."""
    parsed = []
    previous = None
    for item in raw:
        candle = _row(item, frame)
        opening, closing, _ = candle
        if previous is not None and opening <= previous:
            raise invalid('duplicate or unordered candles')
        previous = opening
        if opening < start:
            raise invalid('candle outside requested range')
        if closing >= now:  # Never evaluate or use the still-open candle.
            if opening > _boundary(now, frame):
                raise invalid('future candle')
            continue
        if opening > end:
            raise invalid('candle outside requested range')
        parsed.append(candle)
    return parsed


def _earliest(client, symbol, frame, end, now):
    """Independent oldest-record probe, not just assumption from a short page."""
    raw = client.klines(symbol, frame, 0, end, 1)
    if not raw:
        raise _gap()
    candle = _row(raw[0], frame)
    if candle[0] > end or candle[0] > _boundary(now, frame):
        raise invalid('invalid earliest candle response')
    return candle


def _decimal_string(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _evaluate(result, config, symbol, base, key, candle, history):
    stats = result['stats']
    start, close, target = candle
    n = config['lookback']
    if len(history) < n:
        stats['skipped_insufficient_history'] += 1
    else:
        # 800 digits covers the bounded input decimal strings plus JSON float range.
        # Cross multiplication avoids any rounded division in threshold decisions.
        with localcontext() as ctx:
            ctx.prec = 800
            total = sum(history, Decimal(0))
            minimum = Decimal(str(config['min_average_quote_volume']))
            threshold = Decimal(str(config['increase_threshold_pct']))
            if total == 0:
                stats['skipped_zero_mean'] += 1
            elif total < minimum*n:
                stats['skipped_low_volume'] += 1
            elif target*n*100 >= total*(100+threshold):
                with localcontext() as display:
                    display.prec = 40
                    average = total/n
                    ratio = target*n/total
                    increase = (target*n-total)*100/total
                result['alerts'].append(dict(event_id=f'{key}:{close}', exchange='binance',
                    market='spot', symbol=symbol, base_asset=base, quote_asset='USDT',
                    timeframe=config['timeframe'], open_time_ms=start, close_time_ms=close,
                    lookback=n, average_quote_volume=_decimal_string(average),
                    quote_volume=_decimal_string(target), increase_pct=_decimal_string(increase),
                    volume_ratio=_decimal_string(ratio),
                    chart_url='https://www.tradingview.com/chart/?symbol='+quote('BINANCE:'+symbol, safe='')))
    stats['candles_evaluated'] += 1
    result['cursor_updates'][key] = close


def _scan_symbol(client, config, cursors, result, symbol, base, now):
    frame = config['timeframe']
    step, n = INTERVALS[frame], config['lookback']
    key = f'binance:spot:{symbol}:{frame}'
    latest = _boundary(now, frame)-step  # Open time of latest strictly closed candle.
    if latest < 0:
        raise invalid('server time predates eligible candle history')
    old = cursors.get(key)
    if key in cursors:
        if (type(old) is not int or old < 0 or _boundary(old+1, frame) != old+1 or
                old >= now or old > latest+step-1):
            raise invalid('invalid cursor')
        first = old+1
    else:
        first = latest
    if first > latest:
        return
    final = min(latest, first+(config['max_catchup_candles']-1)*step)
    start = max(0, first-n*step)
    expected = start
    history = deque(maxlen=n)
    first_page = True
    while expected <= final:
        limit = min(PAGE_SIZE, (final-expected)//step+1)
        raw = client.klines(symbol, frame, expected, final+step-1, limit)
        rows = _page(raw, frame, expected, final+step-1, now)
        if not rows:
            if first_page and old is None:
                earliest = _earliest(client, symbol, frame, now, now)
                if earliest[0] > latest and earliest[1] >= now:
                    result['stats']['skipped_insufficient_history'] += 1
                    return  # New listing with no closed target yet.
            raise _gap()
        if first_page and rows[0][0] > expected:
            earliest = _earliest(client, symbol, frame, rows[0][0], now)
            if earliest != rows[0] or rows[0][0] > first or (old is not None and rows[0][0] > old-step+1):
                raise _gap()
            expected = rows[0][0]  # Verified listing prefix only.
        first_page = False
        for candle in rows:
            opening, closing, volume = candle
            if opening != expected:
                raise _gap()
            if opening > final:
                raise invalid('unexpected candle beyond target window')
            if opening >= first:
                _evaluate(result, config, symbol, base, key, candle, history)
            history.append(volume)
            expected += step
    if final < latest:
        result['issues'].append(_issue('BACKLOG_PENDING', symbol, frame, True,
                                      'catch-up limit reached; more closed candles remain'))


def scan(config: dict, cursors: dict[str, int]) -> dict:
    """Public entry point. Inputs are validated by runtime and never mutated."""
    result = dict(alerts=[], cursor_updates={}, issues=[], stats=dict.fromkeys(STAT_KEYS, 0))
    if not config['enabled']:
        return result
    frame = config['timeframe']
    client = BinanceClient()
    try:
        try:
            now = client.server_time()
            symbols = _symbols(client.exchange_info())
        except MarketError as err:
            result['issues'].append(_issue(err.code, None, frame, err.retryable, err.detail))
            return result
        result['stats']['symbols_discovered'] = len(symbols)
        for symbol, base in symbols:
            key = f'binance:spot:{symbol}:{frame}'
            try:
                _scan_symbol(client, config, cursors, result, symbol, base, now)
            except MarketError as err:
                result['stats']['symbols_failed'] += 1
                if key in result['cursor_updates']:
                    result['stats']['symbols_processed'] += 1
                result['issues'].append(_issue(err.code, symbol, frame, err.retryable, err.detail))
                if err.stop:
                    # Scope-wide halt is explicit; unattempted symbols are not successes.
                    result['issues'].append(_issue(err.code, None, frame, err.retryable,
                                                  'scan halted before remaining symbols'))
                    break
            else:
                result['stats']['symbols_processed'] += 1
        result['alerts'].sort(key=lambda alert: (alert['close_time_ms'], alert['symbol']))
        result['stats']['alerts_found'] = len(result['alerts'])
        return result
    finally:
        client.close()
