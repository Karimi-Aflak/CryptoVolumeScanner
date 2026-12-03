"""Run after HQ integration. Synthetic data only; no live Telegram."""
import copy
import json
import socket
import pytest

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*a, **k):
        pytest.fail('Network forbidden in recipient validation')
    monkeypatch.setattr(socket.socket, 'connect', deny)
    monkeypatch.setattr(socket.socket, 'connect_ex', deny)
    monkeypatch.setattr(socket, 'getaddrinfo', deny)

@pytest.fixture
def recipients():
    return [dict(id='qa_a',chat_id='123456789',language='fa',admin=True),
            dict(id='qa_b',chat_id='-1001234567890',language='en',admin=False)]

@pytest.fixture
def load():
    from notifier.recipients import load_recipients
    return load_recipients


def test_two_recipients_default_zones(load, recipients):
    result = load(json.dumps(recipients))
    assert len(result) == 2
    by_id = {r['id']:r for r in result}
    for r in recipients:
        assert by_id[r['id']] == dict(r,timezone='Asia/Tehran' if r['language']=='fa' else 'UTC')


@pytest.mark.parametrize('case', ['empty','no_admin','duplicate_alias','duplicate_chat','bad_alias',
    'bad_chat','bad_language','bad_zone','admin_string','extra','missing_admin','numeric_chat','wrong_root'])
def test_invalid_recipients(load, recipients, case):
    data = copy.deepcopy(recipients)
    if case == 'empty': data = []
    elif case == 'no_admin': data[0]['admin'] = False
    elif case == 'duplicate_alias': data[1]['id'] = data[0]['id']
    elif case == 'duplicate_chat': data[1]['chat_id'] = data[0]['chat_id']
    elif case == 'bad_alias': data[0]['id'] = '../qa'
    elif case == 'bad_chat': data[0]['chat_id'] = 'not-a-number'
    elif case == 'bad_language': data[0]['language'] = 'xx'
    elif case == 'bad_zone': data[0]['timezone'] = 'Not/AZone'
    elif case == 'admin_string': data[0]['admin'] = 'true'
    elif case == 'extra': data[0]['unknown'] = 'value'
    elif case == 'missing_admin': del data[0]['admin']
    elif case == 'numeric_chat': data[0]['chat_id'] = 123456789
    elif case == 'wrong_root': data = {'recipients':data}
    # Contract specifies rejection but not exception type.
    with pytest.raises(Exception):
        load(json.dumps(data))
