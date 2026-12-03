"""Strict config and authenticated encrypted state (never written in plaintext)."""
import json
import re
from cryptography.fernet import Fernet, InvalidToken

class StateError(Exception):
    pass


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def decode(raw):
    def reject(_):
        raise ValueError('nonfinite number')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def number(v, lo, hi, integer=False):
    return (type(v) in (int, float) and lo <= v <= hi
            and (not integer or v == int(v)))


def load_config(path):
    with open(path, 'rb') as f:
        c = decode(f.read())
    fixed = {'schema_version': 1, 'exchange': 'binance', 'market': 'spot', 'quote_asset': 'USDT'}
    ranges = {'lookback': (1, 500, True), 'max_catchup_candles': (1, 500, True),
              'increase_threshold_pct': (0, 100000, False), 'min_average_quote_volume': (0, 10**12, False)}
    if (type(c) is not dict or set(c) != set(fixed) | set(ranges) | {'timeframe', 'enabled'}
        or any(c[k] != v for k,v in fixed.items()) or not number(c['schema_version'], 1, 1, True)
        or c['timeframe'] not in ('1h','4h','8h','12h','1d','1w') or type(c['enabled']) is not bool):
        raise ValueError('invalid config')
    for k, bounds in ranges.items():
        if not number(c[k], *bounds):
            raise ValueError('invalid config')
        if bounds[-1]:
            c[k] = int(c[k])
    c['schema_version'] = 1
    return c


def empty_state():
    return {'schema_version':1,'cursors':{},'outbox':{},'recent_delivered':{},'issues':{}}


def integer(v):
    return type(v) is int and v >= 0


def alias(v):
    return isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',v) is not None


ALERT_KEYS = set('event_id exchange market symbol base_asset quote_asset timeframe open_time_ms close_time_ms lookback average_quote_volume quote_volume increase_pct volume_ratio chart_url'.split())
ISSUE_KEYS = {'code','symbol','timeframe','retryable','detail'}


def validate_state(s):
    try:
        if not (type(s) is dict and set(s) == set(empty_state())): raise ValueError("invalid state")
        if not (type(s['schema_version']) is int and s['schema_version'] == 1): raise ValueError("invalid state")
        if not (all(type(s[k]) is dict for k in ('cursors','outbox','recent_delivered','issues'))): raise ValueError("invalid state")
        if not (all(isinstance(k,str) and integer(v) for k,v in s['cursors'].items())): raise ValueError("invalid state")
        for eid, row in s['outbox'].items():
            if not (set(row) == {'alert','pending','attempts','next_retry_ms'}): raise ValueError("invalid state")
            a = row['alert']
            if not (type(a) is dict and set(a) == ALERT_KEYS and a['event_id'] == eid): raise ValueError("invalid state")
            if not (all(integer(a[k]) for k in ('open_time_ms','close_time_ms','lookback'))): raise ValueError("invalid state")
            if not (all(isinstance(a[k],str) for k in ALERT_KEYS-{'open_time_ms','close_time_ms','lookback'})): raise ValueError("invalid state")
            p = row['pending']
            if not (type(p) is list and p and len(p) == len(set(p)) and all(alias(x) for x in p)): raise ValueError("invalid state")
            for k in ('attempts','next_retry_ms'):
                if not (type(row[k]) is dict and set(row[k]) == set(p)): raise ValueError("invalid state")
                if not (all(integer(v) for v in row[k].values())): raise ValueError("invalid state")
        for row in s['recent_delivered'].values():
            if not (type(row) is dict and all(alias(k) and integer(v) for k,v in row.items())): raise ValueError("invalid state")
        # Issue records are runtime-private values inside the existing issues map.
        for row in s['issues'].values():
            if not (set(row) == {'issue','active','sent','recovery_pending','terminal','last_seen_ms'}): raise ValueError("invalid state")
            if not (set(row['issue']) == ISSUE_KEYS and type(row['active']) is bool): raise ValueError("invalid state")
            if not (integer(row['last_seen_ms'])): raise ValueError("invalid state")
            if not (type(row['sent']) is dict and all(alias(k) and integer(v) for k,v in row['sent'].items())): raise ValueError("invalid state")
            for name in ('recovery_pending','terminal'):
                values = row[name]
                if not (type(values) is list and all(alias(k) for k in values) and len(values)==len(set(values))): raise ValueError('invalid state')
            i=row['issue']
            if not (type(i) is dict and isinstance(i['code'],str) and (i['symbol'] is None or isinstance(i['symbol'],str)) and i['timeframe'] in ('1h','4h','8h','12h','1d','1w') and type(i['retryable']) is bool and isinstance(i['detail'],str)): raise ValueError('invalid state')
        return s
    except (AssertionError, KeyError, TypeError, AttributeError, ValueError):
        raise StateError('invalid state') from None


def cipher(key):
    try:
        import base64
        if not isinstance(key,str) or len(key) != 44 or base64.urlsafe_b64encode(base64.urlsafe_b64decode(key)).decode() != key:
            raise ValueError
        return Fernet(key.encode('ascii'))
    except (ValueError, TypeError, UnicodeError):
        raise StateError('invalid encryption key') from None


def encrypt(s, f):
    validate_state(s)
    return f.encrypt(json.dumps(s, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(',',':')).encode())


def decrypt(raw, f):
    try:
        return validate_state(decode(f.decrypt(raw)))
    except (InvalidToken, ValueError, UnicodeError, StateError):
        raise StateError('invalid encrypted state') from None
