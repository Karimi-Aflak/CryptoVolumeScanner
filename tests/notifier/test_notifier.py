import json
from copy import deepcopy
from unittest.mock import Mock
import pytest
from notifier import load_recipients, send_alert, send_issue, send_test
from notifier import telegram as t
from scripts import get_chat_ids as discovery

TOKEN = '123:dummy_token'
FA = {'id': 'recipient_a', 'chat_id': '123456789', 'language': 'fa', 'admin': True}
EN = {'id': 'recipient_b', 'chat_id': '-1001234567890', 'language': 'en', 'admin': False}
ALERT = {'event_id': 'binance:spot:BTCUSDT:4h:1767225599999', 'exchange': 'binance', 'market': 'spot',
         'symbol': 'BTCUSDT', 'base_asset': 'BTC', 'quote_asset': 'USDT', 'timeframe': '4h',
         'open_time_ms': 1767211200000, 'close_time_ms': 1767225599999, 'lookback': 20,
         'average_quote_volume': '1000000', 'quote_volume': '3100000', 'increase_pct': '210',
         'volume_ratio': '3.1', 'chart_url': 'https://www.tradingview.com/chart/?symbol=BINANCE%3ABTCUSDT'}
ISSUE = {'code': 'API_UNAVAILABLE', 'symbol': None, 'timeframe': '4h', 'retryable': True,
         'detail': 'SECRET_DETAIL 123:dummy_token 123456789'}
OK = (200, {'ok': True, 'result': {'message_id': 1}}, None)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    clock = [100.0]
    sleeps = []
    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(t, '_clock', lambda: clock[0])
    monkeypatch.setattr(t, '_sleep', sleep)
    monkeypatch.setattr(t, '_next_chat', {})
    monkeypatch.setattr(t, '_next_global', 0.)
    monkeypatch.setattr(t, '_cooldown', 0.)
    post = Mock(return_value=OK)
    monkeypatch.setattr(t, '_post', post)
    monkeypatch.setattr(discovery, '_post', post)
    # Any accidentally unmocked real transport fails the test.
    monkeypatch.setattr(t.http.client, 'HTTPSConnection', Mock(side_effect=AssertionError('network disabled')))
    return post, sleeps


def test_defaults():
    fa, en = load_recipients(json.dumps([FA, EN]))
    assert fa['timezone'] == 'Asia/Tehran' and en['timezone'] == 'UTC'
    assert en['chat_id'] == EN['chat_id']
    assert 'timezone' not in FA


@pytest.mark.parametrize('bad', [[], [EN], [FA, FA], [FA, dict(EN, chat_id=FA['chat_id'])],
    [FA, dict(EN, chat_id='+0123456789')], [dict(FA, language='de')], [dict(FA, timezone='Not/AZone')],
    [dict(FA, timezone=None)], [dict(FA, admin=1)], [dict(FA, chat_id=123)], [dict(FA, id='a b')],
    [dict(FA, extra=1)], [{}], {}, [dict(FA, timezone='')], [dict(FA, chat_id='١٢٣')]])
def test_invalid_recipients(bad):
    with pytest.raises(ValueError) as err:
        load_recipients(json.dumps(bad))
    assert '123456789' not in str(err.value)
    assert err.value.__context__ is None


@pytest.mark.parametrize('raw', ['[private_chat_123', '[{"id":"a","id":"b"}]', None])
def test_invalid_json(raw):
    with pytest.raises(ValueError) as err:
        load_recipients(raw)
    assert 'private_chat_123' not in str(err.value)
    assert err.value.__context__ is None


@pytest.mark.parametrize('recipient, heading, local', [(FA, 'هشدار افزایش حجم', '2026-01-01 03:29:59.999+03:30'), (EN, 'Volume increase alert', '2025-12-31 23:59:59.999+00:00')])
def test_alert_payload(offline, recipient, heading, local):
    post, _ = offline
    assert send_alert(ALERT, recipient, TOKEN) == {'ok': True, 'retryable': False, 'code': 'OK'}
    token, method, payload = post.call_args.args
    assert token == TOKEN and method == 'sendMessage'
    assert payload['chat_id'] == recipient['chat_id']
    assert payload['allow_paid_broadcast'] is False and 'parse_mode' not in payload
    text = payload['text']
    for value in (heading, 'BTC/USDT', '4h', '1,000,000 USDT', '3,100,000 USDT', '+210%', '3.1x', '2025-12-31 23:59:59.999+00:00', local, ALERT['chart_url']):
        assert value in text
    assert len(text.encode('utf-16-le')) // 2 <= 4096
    assert TOKEN not in text and recipient['chat_id'] not in text


@pytest.mark.parametrize('recipient, recovered, expected', [(FA, False, 'خطای اسکنر'), (FA, True, 'بازیابی سرویس'), (EN, False, 'Scanner issue'), (EN, True, 'Service recovered')])
def test_issue_localized(offline, recipient, recovered, expected):
    post, _ = offline
    assert send_issue(ISSUE, recipient, TOKEN, recovered=recovered)['ok']
    msg = post.call_args.args[2]['text']
    assert expected in msg and 'API_UNAVAILABLE' in msg
    assert 'SECRET_DETAIL' not in msg and TOKEN not in msg


@pytest.mark.parametrize('code', list(__import__('notifier.i18n', fromlist=['_ISSUES'])._ISSUES))
def test_all_issue_codes(offline, code):
    for r in (FA, EN):
        assert send_issue(dict(ISSUE, code=code, symbol='BTCUSDT'), r, TOKEN)['ok']
        assert code in offline[0].call_args.args[2]['text']


def test_test_message(offline):
    for r, word in ((FA, 'آزمایشی'), (EN, 'test message')):
        assert send_test(r, TOKEN)['ok']
        assert word in offline[0].call_args.args[2]['text']


def test_rate_retry(offline):
    post, sleeps = offline
    post.side_effect = [(429, {'ok': False, 'parameters': {'retry_after': 4}}, '6'), OK]
    assert send_test(FA, TOKEN)['ok'] and post.call_count == 2
    assert sleeps == [6]


def test_rate_long_cooldown(offline):
    post, sleeps = offline
    post.return_value = (429, {'parameters': {'retry_after': 100}}, None)
    expected = {'ok': False, 'retryable': True, 'code': 'RATE_LIMITED'}
    assert send_test(FA, TOKEN) == expected
    assert send_test(EN, TOKEN) == expected
    assert post.call_count == 1 and not sleeps


def test_timeout(offline, capsys, caplog):
    post, sleeps = offline
    post.side_effect = TimeoutError(TOKEN + FA['chat_id'])
    assert send_test(FA, TOKEN) == {'ok': False, 'retryable': True, 'code': 'NETWORK'}
    assert post.call_count == 3 and len(sleeps) == 2
    assert capsys.readouterr() == ('', '') and not caplog.text


@pytest.mark.parametrize('response,code,retryable', [((403, {'description': TOKEN}, None), 'FORBIDDEN', False), ((400, {}, None), 'INVALID_REQUEST', False), ((200, None, None), 'UNKNOWN', True), ((200, {'ok': True}, None), 'UNKNOWN', True), ((200, {'ok': False, 'error_code': 403}, None), 'FORBIDDEN', False)])
def test_failure(offline, response, code, retryable):
    post, _ = offline
    post.return_value = response
    assert send_test(FA, TOKEN) == {'ok': False, 'retryable': retryable, 'code': code}
    assert post.call_count == 1


def test_unexpected_error_is_safe(offline):
    offline[0].side_effect = RuntimeError(TOKEN + FA['chat_id'])
    assert send_test(FA, TOKEN) == {'ok': False, 'retryable': True, 'code': 'UNKNOWN'}


def test_pacing(offline):
    post, sleeps = offline
    for r in (EN, EN, FA, FA):
        assert send_test(r, TOKEN)['ok']
    assert post.call_count == 4
    assert sleeps == pytest.approx([3.1, 0.1, 1.1])


@pytest.mark.parametrize('change', [{'chart_url': 'https://evil.invalid'}, {'increase_pct': 'NaN'}, {'volume_ratio': 'Infinity'}, {'close_time_ms': 'bad'}])
def test_bad_alert_no_http(offline, change):
    assert send_alert(dict(ALERT, **change), FA, TOKEN)['code'] == 'INVALID_REQUEST'
    offline[0].assert_not_called()


def test_invalid_token_no_http(offline):
    assert send_test(FA, 'invalid/token')['code'] == 'INVALID_REQUEST'
    offline[0].assert_not_called()


def test_discovery_ids():
    assert discovery._chat_ids([{'message': {'chat': {'id': 42}, 'text': 'secret'}}, {'my_chat_member': {'chat': {'id': -100}}}, {'message': {'chat': {'id': 42}}}]) == [-100, 42]


def test_discovery_refuses_ci(offline, monkeypatch, capsys):
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    assert discovery.main() == 1
    offline[0].assert_not_called()
    assert 'Local interactive terminal only' in capsys.readouterr().err


def test_real_transport_mock_http(monkeypatch):
    # Restore original function from module source via saved reference below.
    connection = Mock()
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.return_value = None
    response.read.return_value = b'{"ok":true,"result":{"message_id":9}}'
    monkeypatch.setattr(t.http.client, 'HTTPSConnection', Mock(return_value=connection))
    assert REAL_POST(TOKEN, 'sendMessage', {'chat_id': '42', 'text': 'hello'}) == (200, {'ok': True, 'result': {'message_id': 9}}, None)
    t.http.client.HTTPSConnection.assert_called_once_with('api.telegram.org', timeout=8)
    connection.set_debuglevel.assert_called_once_with(0)
    assert connection.request.call_args.args == ('POST', '/bot' + TOKEN + '/sendMessage')
    connection.close.assert_called_once()


REAL_POST = t._post


def test_dst_timezone(offline):
    r = dict(EN, timezone='Europe/Berlin')
    assert send_alert(ALERT, r, TOKEN)['ok']
    assert '2026-01-01 00:59:59.999+01:00' in offline[0].call_args.args[2]['text']


def test_too_long_no_http(offline):
    assert t._deliver('😀' * 2049, FA, TOKEN)['code'] == 'INVALID_REQUEST'
    offline[0].assert_not_called()


@pytest.mark.parametrize('raw', [b'not-json', b'\xff', b'x' * (t._LIMIT + 1)])
def test_transport_malformed_body(monkeypatch, raw):
    connection = Mock()
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.return_value = None
    response.read.return_value = raw
    monkeypatch.setattr(t.http.client, 'HTTPSConnection', Mock(return_value=connection))
    assert REAL_POST(TOKEN, 'sendMessage', {}) == (200, None, None)
    connection.close.assert_called_once()


def test_discovery_safe_errors(offline, monkeypatch, capsys):
    for key in ('CI', 'GITHUB_ACTIONS'):
        monkeypatch.delenv(key, raising=False)
    for stream in (discovery.sys.stdin, discovery.sys.stdout, discovery.sys.stderr):
        monkeypatch.setattr(stream, 'isatty', lambda: True)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', TOKEN)
    offline[0].side_effect = RuntimeError(TOKEN + FA['chat_id'])
    assert discovery.main() == 1
    captured = capsys.readouterr()
    assert TOKEN not in captured.err and FA['chat_id'] not in captured.err
    assert not captured.out
