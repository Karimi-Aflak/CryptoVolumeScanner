"""Read-only Binance public transport. No credentials, redirects or fallback hosts."""
from collections import deque
from datetime import timezone
from email.utils import parsedate_to_datetime
import math
import re
import time

import requests

BASE_URL = 'https://data-api.binance.vision'
WEIGHTS = {'/api/v3/time': 1, '/api/v3/exchangeInfo': 20, '/api/v3/klines': 2}


class MarketError(Exception):
    def __init__(self, code, detail, retryable=True, stop=False):
        super().__init__(detail)
        self.code, self.detail, self.retryable, self.stop = code, detail, retryable, stop


def invalid(detail='invalid market data'):
    return MarketError('INVALID_DATA', detail)


class BinanceClient:
    """One scan/session; injectable transport and clocks for deterministic tests."""
    def __init__(self, session=None, *, clock=time.monotonic, sleep=time.sleep,
                 wall_clock=time.time, deadline_seconds=600):
        self.session = session if session is not None else requests.Session()
        if session is None:
            self.session.trust_env = False
        self.clock, self.sleep, self.wall_clock = clock, sleep, wall_clock
        self.deadline = clock() + deadline_seconds
        self.last_request = None
        self.limits = {60: 1200}  # Conservative fallback before discovery.
        self.history = deque()
        self.observed = {}  # interval -> (monotonic timestamp, reported usage)

    def close(self):
        self.session.close()

    def _remaining(self):
        left = self.deadline - self.clock()
        if left <= 0:
            raise MarketError('API_UNAVAILABLE', 'scan deadline reached', stop=True)
        return left

    def _wait(self, seconds):
        if seconds >= self._remaining():
            raise MarketError('API_UNAVAILABLE', 'scan deadline reached', stop=True)
        if seconds > 0:
            self.sleep(seconds)
        self._remaining()

    def configure_limits(self, info):
        units = {'SECOND': 1, 'MINUTE': 60, 'HOUR': 3600, 'DAY': 86400}
        parsed = {}
        for entry in info.get('rateLimits', []):
            if not isinstance(entry, dict) or entry.get('rateLimitType') != 'REQUEST_WEIGHT':
                continue
            label = entry.get('interval')
            unit = units.get(label) if isinstance(label, str) else None
            n, limit = entry.get('intervalNum'), entry.get('limit')
            if unit and type(n) is int and n > 0 and type(limit) is int and limit > 0:
                seconds = unit * n
                parsed[seconds] = min(parsed.get(seconds, limit), limit)
        if parsed:
            self.limits = parsed

    def _pace(self, weight):
        while True:
            self._remaining()
            now = self.clock()
            horizon = max(self.limits)
            while self.history and now - self.history[0][0] >= horizon:
                self.history.popleft()
            delay = 0 if self.last_request is None else max(0, .1 - (now-self.last_request))
            for interval, limit in self.limits.items():
                budget = max(1, int(limit * .8))
                if weight > budget:
                    raise MarketError('RATE_LIMITED', 'request exceeds safe weight budget', stop=True)
                active = [(t, w) for t, w in self.history if now-t < interval]
                local = sum(w for _, w in active)
                if local + weight > budget:
                    delay = max(delay, active[0][0] + interval - now)
                observed = self.observed.get(interval)
                if observed and now-observed[0] < interval:
                    if observed[1] + weight > budget:
                        delay = max(delay, observed[0] + interval - now)
            if delay <= 1e-8:
                self.last_request = now
                self.history.append((now, weight))
                for interval, (stamp, used) in list(self.observed.items()):
                    if now-stamp < interval:
                        self.observed[interval] = (stamp, used+weight)
                return
            self._wait(delay + 1e-6)

    def _headers(self, headers):
        for key, value in headers.items():
            match = re.fullmatch(r'x-mbx-used-weight-(\d+)([smhd])', key.lower())
            if match:
                interval = int(match[1]) * {'s':1, 'm':60, 'h':3600, 'd':86400}[match[2]]
            elif key.lower() == 'x-mbx-used-weight':
                interval = 60
            else:
                continue
            try:
                used = int(value)
            except (ValueError, TypeError):
                continue
            if interval > 0 and used >= 0:
                self.observed[interval] = (self.clock(), used)

    def _retry_after(self, headers, fallback):
        value = next((v for k,v in headers.items() if k.lower() == 'retry-after'), None)
        if value is None:
            return fallback
        try:
            seconds = float(value)
        except (ValueError, TypeError):
            try:
                date = parsedate_to_datetime(value)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                seconds = date.timestamp() - self.wall_clock()
            except (ValueError, TypeError, OverflowError):
                return fallback
        return max(0, seconds) if math.isfinite(seconds) else fallback

    def _get(self, path, params=None):
        for attempt in range(3):
            self._pace(WEIGHTS[path])
            left = self._remaining()
            try:
                response = self.session.get(BASE_URL + path, params=params,
                    timeout=(min(5, left/2), min(10, left/2)), allow_redirects=False)
            except requests.exceptions.SSLError:
                raise MarketError('ACCESS_DENIED', 'TLS verification failed', False, True) from None
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 2:
                    raise MarketError('API_UNAVAILABLE', 'market data request failed') from None
                self._wait(2**attempt)
                continue
            except requests.RequestException:
                raise MarketError('API_UNAVAILABLE', 'market data request failed') from None
            self._headers(response.headers)
            status = response.status_code
            if status in (403, 418, 451) or 300 <= status < 400:
                raise MarketError('ACCESS_DENIED', 'market data access denied', False, True)
            if status == 429:
                delay = self._retry_after(response.headers, 2**attempt)
                if attempt == 2 or delay > 30 or delay >= self._remaining():
                    raise MarketError('RATE_LIMITED', 'market data rate limited', True, True)
                self._wait(delay)
                continue
            if 500 <= status < 600 or status == 408:
                if attempt == 2:
                    raise MarketError('API_UNAVAILABLE', 'market data request failed')
                self._wait(2**attempt)
                continue
            if status != 200:
                raise MarketError('API_UNAVAILABLE', 'market data request rejected', False)
            try:
                return response.json()
            except ValueError:
                raise invalid('invalid JSON response') from None
        raise AssertionError('unreachable retry loop')

    def server_time(self):
        data = self._get('/api/v3/time')
        if not isinstance(data, dict) or type(data.get('serverTime')) is not int or data['serverTime'] <= 0:
            raise invalid('invalid server time')
        return data['serverTime']

    def exchange_info(self):
        data = self._get('/api/v3/exchangeInfo')
        if not isinstance(data, dict) or not isinstance(data.get('symbols'), list):
            raise invalid('invalid symbol discovery response')
        if not isinstance(data.get('rateLimits', []), list):
            raise invalid('invalid rate limits response')
        self.configure_limits(data)
        return data

    def klines(self, symbol, timeframe, start, end, limit):
        if not 1 <= limit <= 1000 or not 0 <= start <= end:
            raise ValueError('invalid internal kline request bounds')
        data = self._get('/api/v3/klines', {'symbol': symbol, 'interval': timeframe,
            'startTime': start, 'endTime': end, 'limit': limit, 'timeZone': '0'})
        if not isinstance(data, list) or len(data) > limit:
            raise invalid('invalid kline page')
        return data
