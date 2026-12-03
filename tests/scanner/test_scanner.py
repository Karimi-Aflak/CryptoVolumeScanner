import copy
from datetime import datetime, timezone
import json

import pytest
import requests

from scanner import engine
from scanner.binance import BASE_URL, BinanceClient

STEP = engine.INTERVALS['4h']
NOW = 100_000 * STEP
LAST = NOW - STEP
KEY = 'binance:spot:BTCUSDT:4h'
DEFAULT = dict(schema_version=1, exchange='binance', market='spot', quote_asset='USDT',
               timeframe='4h', lookback=20, increase_threshold_pct=100,
               min_average_quote_volume=100000, max_catchup_candles=120, enabled=True)


def candle(start, volume='1000000', step=STEP):
    return [start, '1', '1', '1', '1', '999999999999', start+step-1, str(volume), 1, '0', '0', '0']


def history(last=LAST, count=21, target='3100000', step=STEP):
    return [candle(last-i*step, target if i == 0 else '1000000', step) for i in reversed(range(count))]


def symbol(name='BTCUSDT', **changes):
    return dict(symbol=name, baseAsset=name.removesuffix('USDT'), quoteAsset='USDT',
                status='TRADING', isSpotTradingAllowed=True) | changes


class Clock:
    def __init__(self):
        self.now = 0.
        self.sleeps = []
    def monotonic(self):
        return self.now
    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class Response:
    def __init__(self, data=None, status=200, headers=None):
        self.data, self.status_code, self.headers = data, status, headers or {}
    def json(self):
        if isinstance(self.data, Exception):
            raise self.data
        return copy.deepcopy(self.data)


class Session:
    def __init__(self, rows=None, symbols=None, now=NOW, hook=None, limits=None):
        self.rows = rows if rows is not None else {'BTCUSDT': history()}
        self.symbols = symbols if symbols is not None else [symbol()]
        self.now, self.hook, self.limits = now, hook, limits or []
        self.calls = []
        self.closed = False
    def get(self, url, *, params, timeout, allow_redirects):
        assert url.startswith(BASE_URL + '/api/v3/')
        assert not allow_redirects and 0 < timeout[0] <= 5 and 0 < timeout[1] <= 10
        path = url.removeprefix(BASE_URL)
        self.calls.append((path, copy.deepcopy(params)))
        if self.hook:
            response = self.hook(path, params, self)
            if response is not None:
                return response
        if path.endswith('/time'):
            return Response({'serverTime': self.now})
        if path.endswith('/exchangeInfo'):
            return Response({'symbols': self.symbols, 'rateLimits': self.limits})
        assert path.endswith('/klines')
        assert params['timeZone'] == '0' and 1 <= params['limit'] <= 1000
        rows = [r for r in self.rows.get(params['symbol'], []) if params['startTime'] <= r[0] <= params['endTime']]
        return Response(rows[:params['limit']])
    def close(self):
        self.closed = True


def run(monkeypatch, session=None, config=None, cursors=None, deadline=600):
    session = session or Session()
    clock = Clock()
    monkeypatch.setattr(engine, 'BinanceClient', lambda: BinanceClient(session, clock=clock.monotonic,
        sleep=clock.sleep, deadline_seconds=deadline))
    config = DEFAULT | (config or {})
    cursors = {} if cursors is None else cursors
    before = copy.deepcopy((config, cursors))
    result = engine.scan(config, cursors)
    assert (config, cursors) == before
    assert set(result) == {'alerts','cursor_updates','issues','stats'}
    assert set(result['stats']) == set(engine.STAT_KEYS)
    assert all(type(v) is int and v >= 0 for v in result['stats'].values())
    assert all(set(i) == {'code','symbol','timeframe','retryable','detail'} for i in result['issues'])
    json.dumps(result, allow_nan=False)
    assert session.closed or not config['enabled']
    return result, session, clock


def test_exact_example_and_contract(monkeypatch):
    result, session, _ = run(monkeypatch, config={'increase_threshold_pct':210})
    assert result['alerts'] == [dict(event_id=f'{KEY}:{NOW-1}', exchange='binance', market='spot',
        symbol='BTCUSDT', base_asset='BTC', quote_asset='USDT', timeframe='4h', open_time_ms=LAST,
        close_time_ms=NOW-1, lookback=20, average_quote_volume='1000000', quote_volume='3100000',
        increase_pct='210', volume_ratio='3.1', chart_url='https://www.tradingview.com/chart/?symbol=BINANCE%3ABTCUSDT')]
    assert result['cursor_updates'] == {KEY:NOW-1}
    assert result['stats']['candles_evaluated'] == 1
    assert not result['issues']
    assert [p for p,_ in session.calls].count('/api/v3/time') == 1


@pytest.mark.parametrize('volume,threshold,expected', [('1999999.99999999',100,0), ('2000000',100,1),
    ('2000000.00000001',100,1), ('1000000',1e-300,0), ('1000000',0,1)])
def test_threshold(monkeypatch, volume, threshold, expected):
    result, _, _ = run(monkeypatch, Session({'BTCUSDT':history(target=volume)}), {'increase_threshold_pct':threshold})
    assert len(result['alerts']) == expected


def test_live_and_equal_close(monkeypatch):
    # Add enough prior history to verify correct previous target.
    rows = history(count=22)+[candle(NOW,'999999999999999')]
    r,_,_ = run(monkeypatch, Session({'BTCUSDT':rows},now=NOW-1))
    assert not r['alerts'] and r['cursor_updates'] == {KEY:NOW-STEP-1}
    r,_,_ = run(monkeypatch, Session({'BTCUSDT':rows}))
    assert r['alerts'][0]['quote_volume'] == '3100000'


def test_week_monday(monkeypatch):
    step = engine.INTERVALS['1w']
    now = int(datetime(2026,11,30,tzinfo=timezone.utc).timestamp()*1000)
    r,_,_ = run(monkeypatch, Session({'BTCUSDT':history(now-step,step=step)},now=now), {'timeframe':'1w'})
    assert r['cursor_updates'] == {'binance:spot:BTCUSDT:1w':now-1}
    assert r['alerts'][0]['open_time_ms'] == now-step


def test_catchup_limit_and_resume(monkeypatch):
    rows = history(count=26)
    old = NOW-6*STEP-1
    r,_,_ = run(monkeypatch, Session({'BTCUSDT':rows}), {'max_catchup_candles':2}, {KEY:old})
    assert r['cursor_updates'] == {KEY:old+2*STEP}
    assert r['stats']['candles_evaluated'] == 2
    assert r['issues'][0]['code'] == 'BACKLOG_PENDING'
    r2,_,_ = run(monkeypatch, Session({'BTCUSDT':rows}), cursors=r['cursor_updates'])
    assert r2['stats']['candles_evaluated'] == 4 and r2['cursor_updates'] == {KEY:NOW-1}
    r3,s,_ = run(monkeypatch,cursors=r2['cursor_updates'])
    assert not r3['alerts'] and not r3['cursor_updates']
    assert len(s.calls)==2


def test_pagination_maximum(monkeypatch):
    rows=history(count=1000)
    # Correct starting cursor for 500 targets and 500 preceding candles.
    r,s,_ = run(monkeypatch,Session({'BTCUSDT':rows}),{'lookback':500,'max_catchup_candles':500}, {KEY:NOW-500*STEP-1})
    pages=[p for path,p in s.calls if path.endswith('klines')]
    assert [p['limit'] for p in pages]==[500,500]
    assert pages[1]['startTime']==pages[0]['startTime']+500*STEP
    assert r['stats']['candles_evaluated']==500 and r['cursor_updates']=={KEY:NOW-1}


@pytest.mark.parametrize('baseline,expected', [('0','skipped_zero_mean'), ('99999','skipped_low_volume'), ('100000',None)])
def test_liquidity(monkeypatch,baseline,expected):
    rows=[candle(LAST-i*STEP,baseline) for i in reversed(range(1,21))]+[candle(LAST,'3100000')]
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}))
    assert r['cursor_updates']=={KEY:NOW-1}
    if expected:
        assert r['stats'][expected]==1 and not r['alerts']
    else:
        assert len(r['alerts'])==1


def test_new_listing(monkeypatch):
    r,s,_=run(monkeypatch,Session({'BTCUSDT':history(count=3)}))
    assert r['cursor_updates']=={KEY:NOW-1} and r['stats']['skipped_insufficient_history']==1 and not r['issues']
    assert any(p and p.get('startTime')==0 for _,p in s.calls)
    r,_,_=run(monkeypatch,Session({'BTCUSDT':[candle(NOW)]}))
    assert not r['issues'] and not r['cursor_updates'] and r['stats']['skipped_insufficient_history']==1


def test_missing_prefix_not_listing(monkeypatch):
    rows=history(count=30)
    def hook(path,p,s):
        if path.endswith('klines') and p['startTime']!=0:
            return Response(rows[-10:])
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows},hook=hook))
    assert r['issues'][0]['code']=='DATA_GAP' and not r['cursor_updates']


def test_gap_preserves_contiguous_prefix(monkeypatch):
    rows=history(count=26)
    missing=NOW-3*STEP
    rows=[row for row in rows if row[0]!=missing]
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}),cursors={KEY:NOW-5*STEP-1})
    assert r['issues'][0]['code']=='DATA_GAP'
    assert r['cursor_updates']=={KEY:missing-1} and r['stats']['candles_evaluated']==2
    assert r['stats']['symbols_processed']==r['stats']['symbols_failed']==1


@pytest.mark.parametrize('bad', ['NaN','Infinity','-1','1e9',None,1.0,''])
def test_bad_volume(monkeypatch,bad):
    rows=history();rows[-1][7]=bad
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}))
    assert not r['cursor_updates'] and r['issues'][0]['code']=='INVALID_DATA'


@pytest.mark.parametrize('kind',['short','close','duplicate','reverse','bool_time'])
def test_bad_row(monkeypatch,kind):
    rows=history()
    if kind=='short': rows[-1]=rows[-1][:7]
    elif kind=='close': rows[-1][6]+=1
    elif kind=='duplicate': rows[-1]=rows[-2].copy()
    elif kind=='reverse': rows[-2],rows[-1]=rows[-1],rows[-2]
    else: rows[-1][6]=True
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}))
    assert not r['cursor_updates'] and r['issues'][0]['code']=='INVALID_DATA'


@pytest.mark.parametrize('cursor',[True,-1,None,NOW-2,NOW+STEP-1])
def test_bad_cursor(monkeypatch,cursor):
    r,_,_=run(monkeypatch,cursors={KEY:cursor})
    assert not r['cursor_updates'] and r['issues'][0]['code']=='INVALID_DATA'


def test_discovery_filter_and_sort(monkeypatch):
    symbols=[symbol('ZZZUSDT'),symbol('AAAUSDT'),symbol('HALTUSDT',status='HALT'),
        symbol('NOSTUSDT',isSpotTradingAllowed=False),symbol('ETHBTC',quoteAsset='BTC')]
    r,s,_=run(monkeypatch,Session({'ZZZUSDT':history(),'AAAUSDT':history()},symbols))
    assert r['stats']['symbols_discovered']==2
    assert [a['symbol'] for a in r['alerts']]==['AAAUSDT','ZZZUSDT']
    assert {p['symbol'] for path,p in s.calls if path.endswith('klines')}=={'ZZZUSDT','AAAUSDT'}


@pytest.mark.parametrize('path',['/api/v3/time','/api/v3/exchangeInfo'])
def test_discovery_failure(monkeypatch,path):
    def hook(p,params,s):
        if p==path: return Response(status=503)
    r,s,_=run(monkeypatch,Session(hook=hook))
    assert not r['cursor_updates'] and r['issues'][0]['symbol'] is None
    assert r['issues'][0]['code']=='API_UNAVAILABLE'
    assert sum(p==path for p,_ in s.calls)==3


def test_partial_timeout(monkeypatch):
    def hook(path,p,s):
        if path.endswith('klines') and p['symbol']=='AAAUSDT': raise requests.Timeout('sensitive raw data')
    r,s,_=run(monkeypatch,Session({'ZZZUSDT':history()},[symbol('AAAUSDT'),symbol('ZZZUSDT')],hook=hook))
    assert r['cursor_updates']=={'binance:spot:ZZZUSDT:4h':NOW-1}
    assert r['issues'][0]['symbol']=='AAAUSDT' and 'sensitive' not in str(r)
    assert sum(p and p.get('symbol')=='AAAUSDT' for _,p in s.calls if p)==3


@pytest.mark.parametrize('status',[403,418,451,302])
def test_access_denied_global_stop(monkeypatch,status):
    def hook(path,p,s):
        if path.endswith('klines'): return Response(status=status)
    r,s,_=run(monkeypatch,Session(symbols=[symbol('AAAUSDT'),symbol('ZZZUSDT')],hook=hook))
    assert not r['cursor_updates'] and all(i['code']=='ACCESS_DENIED' for i in r['issues'])
    assert sum(path.endswith('klines') for path,_ in s.calls)==1


def test_429_retry_after(monkeypatch):
    def hook(path,p,s):
        if path.endswith('klines') and sum(a.endswith('klines') for a,_ in s.calls)==1:
            return Response(status=429,headers={'Retry-After':'4'})
    r,s,clock=run(monkeypatch,Session(hook=hook))
    assert r['cursor_updates'] and not r['issues'] and 4 in clock.sleeps


def test_429_long_retry_stops(monkeypatch):
    def hook(path,p,s):
        if path.endswith('klines'): return Response(status=429,headers={'Retry-After':'90'})
    r,s,clock=run(monkeypatch,Session(hook=hook))
    assert not r['cursor_updates'] and r['issues'][0]['code']=='RATE_LIMITED' and clock.now<1


def test_weight_header_wait(monkeypatch):
    def hook(path,p,s):
        if path.endswith('exchangeInfo'):
            return Response({'symbols':[symbol()], 'rateLimits':[dict(rateLimitType='REQUEST_WEIGHT', interval='MINUTE',intervalNum=1,limit=100)]},headers={'X-MBX-USED-WEIGHT-1M':'80'})
    r,s,clock=run(monkeypatch,Session(hook=hook))
    assert r['cursor_updates'] and clock.now>=60


def test_deadline(monkeypatch):
    r,s,_=run(monkeypatch,deadline=.05)
    assert not r['cursor_updates'] and r['issues'][0]['symbol'] is None and r['issues'][0]['code']=='API_UNAVAILABLE'


def test_disabled(monkeypatch):
    r,s,_=run(monkeypatch,config={'enabled':False})
    assert not s.calls and not r['issues'] and not r['cursor_updates']


def test_live_row_returned_in_short_listing_page(monkeypatch):
    rows=history(count=3)
    def hook(path,p,s):
        if path.endswith('klines') and p['startTime']!=0:
            return Response(rows+[candle(NOW,'999999999999999')])
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows},hook=hook))
    assert r['cursor_updates']=={KEY:NOW-1} and not r['alerts'] and not r['issues']
    assert r['stats']['skipped_insufficient_history']==1


def test_short_page_resumes(monkeypatch):
    rows=history()
    def hook(path,p,s):
        if path.endswith('klines'):
            return Response([row for row in rows if p['startTime']<=row[0]<=p['endTime']][:min(7,p['limit'])])
    r,s,_=run(monkeypatch,Session({'BTCUSDT':rows},hook=hook))
    assert r['cursor_updates']=={KEY:NOW-1} and len(r['alerts'])==1
    assert len([p for a,p in s.calls if a.endswith('klines')])==3


def test_gap_between_pages(monkeypatch):
    rows=history(count=510)
    missing=rows[500][0]
    rows.pop(500)
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}),{'max_catchup_candles':500}, {KEY:NOW-490*STEP-1})
    assert r['cursor_updates']=={KEY:missing-1} and r['issues'][0]['code']=='DATA_GAP'


def test_429_exhausted(monkeypatch):
    def hook(path,p,s):
        if path.endswith('klines'): return Response(status=429,headers={'Retry-After':'1'})
    r,s,_=run(monkeypatch,Session(hook=hook))
    assert not r['cursor_updates'] and r['issues'][0]['code']=='RATE_LIMITED'
    assert sum(a.endswith('klines') for a,_ in s.calls)==3


@pytest.mark.parametrize('bad',[{'symbols':None},{'symbols':[{}]},{'symbols':[symbol(),symbol()]}])
def test_invalid_discovery(monkeypatch,bad):
    def hook(path,p,s):
        if path.endswith('exchangeInfo'): return Response(bad)
    r,_,_=run(monkeypatch,Session(hook=hook))
    assert not r['cursor_updates'] and r['issues'][0]['code']=='INVALID_DATA' and r['issues'][0]['symbol'] is None


def test_reactivation_gap_not_skipped(monkeypatch):
    rows=history(count=3)
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows}),cursors={KEY:NOW-10*STEP-1})
    assert not r['cursor_updates'] and r['issues'][0]['code']=='DATA_GAP'


def test_second_page_failure_preserves_evaluations(monkeypatch):
    rows=history(count=510)
    def hook(path,p,s):
        if path.endswith('klines') and p['startTime']>=rows[500][0]:
            return Response(status=503)
    r,_,_=run(monkeypatch,Session({'BTCUSDT':rows},hook=hook),{'max_catchup_candles':500}, {KEY:NOW-490*STEP-1})
    assert r['cursor_updates']=={KEY:rows[500][0]-1} and r['issues'][0]['code']=='API_UNAVAILABLE'
    assert r['stats']['candles_evaluated']==480
