"""Synchronous, free Telegram transport; errors are reduced to safe codes."""
import http.client
import json
import re
import threading
import time
from decimal import InvalidOperation
from zoneinfo import ZoneInfoNotFoundError

from .i18n import format_alert, format_issue, format_test
from .recipients import _validate_recipient

_TOKEN = re.compile(r'[0-9]+:[A-Za-z0-9_-]+\Z')
_ATTEMPTS = 3
_MAX_WAIT = 15.0
_TIMEOUT = 8
_LIMIT = 1024 * 1024
_lock = threading.Lock()
_next_global = 0.0
_next_chat = {}
_cooldown = 0.0
_clock = time.monotonic
_sleep = time.sleep


def _result(code):
    return {'ok': code == 'OK', 'retryable': code in {'RATE_LIMITED', 'NETWORK', 'UNKNOWN'}, 'code': code}


def _valid_token(token):
    return isinstance(token, str) and len(token) <= 256 and bool(_TOKEN.fullmatch(token))


def _post(token, method, payload):
    """Fixed TLS host, POST body, no proxies/redirects or HTTP debug logging."""
    if not _valid_token(token) or method not in ('sendMessage', 'getUpdates'):
        return 400, {}, None
    conn = http.client.HTTPSConnection('api.telegram.org', timeout=_TIMEOUT)
    conn.set_debuglevel(0)
    try:
        conn.request('POST', '/bot' + token + '/' + method,
                     body=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                     headers={'Content-Type': 'application/json'})
        response = conn.getresponse()
        status = response.status
        retry_after = response.getheader('Retry-After')
        raw = response.read(_LIMIT + 1)
        try:
            data = json.loads(raw) if len(raw) <= _LIMIT else None
        except (ValueError, UnicodeError, RecursionError):
            data = None
        return status, data, retry_after
    finally:
        conn.close()


def _delay(data, header):
    values = []
    if isinstance(data, dict) and isinstance(data.get('parameters'), dict):
        seconds = data['parameters'].get('retry_after')
        if type(seconds) is int and seconds >= 0:
            values.append(min(seconds, 10**12))
    if isinstance(header, str) and len(header) <= 20 and header.isascii() and header.isdecimal():
        values.append(min(int(header), 10**12))
    return max(values, default=3)


def _classify(status, data):
    api_code = data.get('error_code') if isinstance(data, dict) else None
    if status == 429 or api_code == 429:
        return 'RATE_LIMITED'
    if status in (401, 403) or api_code in (401, 403):
        return 'FORBIDDEN'
    if status >= 500 or (type(api_code) is int and api_code >= 500):
        return 'NETWORK'
    if 400 <= status < 500 or (type(api_code) is int and 400 <= api_code < 500):
        return 'INVALID_REQUEST'
    if status == 200 and isinstance(data, dict) and data.get('ok') is True:
        message = data.get('result')
        if isinstance(message, dict) and type(message.get('message_id')) is int and message['message_id'] > 0:
            return 'OK'
    return 'UNKNOWN'


def _deliver(text, recipient, token):
    global _next_global, _cooldown
    if not _valid_token(token) or not text or len(text.encode('utf-16-le')) // 2 > 4096:
        return _result('INVALID_REQUEST')
    chat = recipient['chat_id']
    payload = {'chat_id': chat, 'text': text, 'link_preview_options': {'is_disabled': True},
               'allow_paid_broadcast': False}
    # One process-wide lock serializes pacing and cooldown. No chat identifiers are logged.
    with _lock:
        for attempt in range(_ATTEMPTS):
            now = _clock()
            wait = max(0.0, _next_global - now, _next_chat.get(chat, 0.0) - now, _cooldown - now)
            if wait > _MAX_WAIT:
                return _result('RATE_LIMITED')
            if wait:
                _sleep(wait)
            # Measure from completion, avoiding bursts when calls are slow.
            try:
                status, data, header = _post(token, 'sendMessage', payload)
                code = _classify(status, data)
            except (OSError, http.client.HTTPException):
                code = 'NETWORK'
                data, header = None, None
            except Exception:
                # Unexpected transport errors may contain secrets; never stringify them.
                code = 'UNKNOWN'
                data, header = None, None
            now = _clock()
            _next_global = now + 0.1
            _next_chat[chat] = now + (3.1 if chat.startswith('-') else 1.1)
            # Remove expired entries to bound memory to recently active chats.
            for old in tuple(_next_chat):
                if _next_chat[old] <= now:
                    del _next_chat[old]
            if code == 'RATE_LIMITED':
                delay = max(1.0, _delay(data, header))
                _cooldown = max(_cooldown, now + delay)
                if delay > _MAX_WAIT:
                    return _result(code)
            elif code == 'NETWORK':
                _next_global = max(_next_global, now + 2**attempt)
            else:
                # Unknown response is ambiguous; defer to durable runtime retry.
                return _result(code)
            if attempt == _ATTEMPTS - 1:
                return _result(code)
    return _result('UNKNOWN')


def _send(formatter, recipient, token, *args):
    try:
        normalized = _validate_recipient(recipient)
        text = formatter(normalized, *args)
        return _deliver(text, normalized, token)
    except (ValueError, TypeError, KeyError, OverflowError, InvalidOperation, ZoneInfoNotFoundError):
        return _result('INVALID_REQUEST')
    except Exception:
        return _result('UNKNOWN')


def send_alert(alert: dict, recipient: dict, token: str) -> dict:
    return _send(lambda r: format_alert(alert, r), recipient, token)


def send_issue(issue: dict, recipient: dict, token: str, *, recovered: bool = False) -> dict:
    # Runner owns admin selection, including recovery routing.
    return _send(lambda r: format_issue(issue, r, recovered), recipient, token)


def send_test(recipient: dict, token: str) -> dict:
    return _send(format_test, recipient, token)
