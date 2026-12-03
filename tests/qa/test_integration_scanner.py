"""Public scanner API + mocked requests transport, no live Binance.
If transport differs, HQ must adapt the fixture, not the expected behavior.
"""
import copy
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import socket
from urllib.parse import urlsplit, parse_qs
import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
STATS = {'symbols_discovered','symbols_processed','candles_evaluated','alerts_found',
         'skipped_low_volume','skipped_insufficient_history','skipped_zero_mean','symbols_failed'}
ALERT = {'event_id','exchange','market','symbol','base_asset','quote_asset','timeframe','open_time_ms',
         'close_time_ms','lookback','average_quote_volume','quote_volume','increase_pct','volume_ratio','chart_url'}

@pytest.fixture
def fake_market(monkeypatch):
    def deny(*a,**k): pytest.fail('Unexpected real network access')
    monkeypatch.setattr(socket.socket,'connect',deny)
    monkeypatch.setattr(socket.socket,'connect_ex',deny)
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    class Market:
        def __init__(self):
            self.rows = []
            self.now = 0
            self.calls = []
        def request(self, method, url, **kwargs):
            path = urlsplit(url).path
            assert method.upper() == 'GET'
            assert path in {'/api/v3/time','/api/v3/exchangeInfo','/api/v3/klines'}
            self.calls.append(path)
            if path.endswith('/time'):
                payload = {'serverTime': self.now}
            elif path.endswith('/exchangeInfo'):
                payload = {'timezone':'UTC','serverTime':self.now,'rateLimits':[{'rateLimitType':'REQUEST_WEIGHT','interval':'MINUTE','intervalNum':1,'limit':6000}], 'exchangeFilters':[], 'symbols':[
                    {'symbol':'BTCUSDT','status':'TRADING','isSpotTradingAllowed':True,'baseAsset':'BTC','quoteAsset':'USDT','permissions':['SPOT'],'permissionSets':[['SPOT']]},
                    {'symbol':'ETHUSDT','status':'BREAK','isSpotTradingAllowed':True,'baseAsset':'ETH','quoteAsset':'USDT'},
                    {'symbol':'ETHBTC','status':'TRADING','isSpotTradingAllowed':True,'baseAsset':'ETH','quoteAsset':'BTC'}]}
            else:
                params = {k:v[0] for k,v in parse_qs(urlsplit(url).query).items()}
                params.update(kwargs.get('params') or {})
                assert params['symbol'] == 'BTCUSDT'
                assert str(params.get('timeZone','0')) in {'0','00:00','0:00','+00:00'}
                limit = int(params.get('limit',500)); assert 1 <= limit <= 1000
                rows = [r for r in self.rows if int(params.get('startTime',0)) <= r[0] <= int(params.get('endTime',2**63-1))]
                payload = rows[:limit] if 'startTime' in params else rows[-limit:]
            response = requests.Response(); response.status_code = 200
            response._content = json.dumps(payload).encode(); response.url = url
            response.headers['Content-Type'] = 'application/json'
            response.headers['X-MBX-USED-WEIGHT-1M'] = '1'
            return response
    market = Market()
    def request(session,method,url,**kw): return market.request(method,url,**kw)
    monkeypatch.setattr(requests.sessions.Session,'request',request)
    return market


def candle(start, width, quote):
    return [start,'1','1','1','1','7',start+width-1,str(quote),1,'0','0','0']

@pytest.mark.parametrize('timeframe,width', [('4h',14400000),('1w',604800000)])
@pytest.mark.parametrize('baseline,target,expected', [('100','200',True),('100','199.999',False),('0','1000',False),('49','1000',False)])
def test_bootstrap_closed_quote_boundary(fake_market,timeframe,width,baseline,target,expected):
    from scanner.engine import scan
    start = int(datetime(2026,1,5,tzinfo=timezone.utc).timestamp()*1000) # Monday, UTC
    fake_market.rows = [candle(start+i*width,width,v) for i,v in enumerate([baseline,baseline,target,'99999999'])]
    fake_market.now = start+3*width+60000
    config = json.loads((ROOT/'tests/fixtures/default_config.json').read_text()); config.update(timeframe=timeframe,lookback=2,min_average_quote_volume=50)
    cursors = {}; before = copy.deepcopy(config)
    result = scan(config,cursors)
    assert config == before and cursors == {}
    assert set(result) == {'alerts','cursor_updates','issues','stats'}
    assert set(result['stats']) == STATS
    assert all(type(v) is int and v >= 0 for v in result['stats'].values())
    assert not result['issues']
    assert result['stats']['symbols_discovered'] == 1
    close = start+3*width-1
    assert result['cursor_updates'] == {f'binance:spot:BTCUSDT:{timeframe}':close}
    assert len(result['alerts']) == int(expected)
    assert fake_market.calls.count('/api/v3/time') == 1
    if expected:
        a = result['alerts'][0]; assert set(a) == ALERT
        assert a['event_id'] == f'binance:spot:BTCUSDT:{timeframe}:{close}'
        assert a['close_time_ms'] == close
        for key,value in [('average_quote_volume',100),('quote_volume',200),('increase_pct',100),('volume_ratio',2)]:
            assert isinstance(a[key],str) and Decimal(a[key]) == value
