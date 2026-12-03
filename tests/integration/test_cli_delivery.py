"""Test actual CLI, scanner, Telegram formatting and encrypted Git with fake I/O."""
import json
from pathlib import Path
import socket
import subprocess

from cryptography.fernet import Fernet
import requests

import main
from notifier import telegram
from runtime.state import decrypt


def test_cli_sends_bilingual_once_and_retains_only_ciphertext(tmp_path, monkeypatch, capsys):
    def no_network(*args, **kwargs):
        raise AssertionError('Offline test attempted a real network call')
    monkeypatch.setattr(socket.socket, 'connect', no_network)
    monkeypatch.setattr(socket.socket, 'connect_ex', no_network)
    monkeypatch.setattr(socket, 'getaddrinfo', no_network)
    step = 14_400_000
    now = step * 125_000 + 60_000
    target_close = step * 125_000 - 1
    rows = [[i*step,'1','1','1','1','1',(i+1)*step-1,
             '3100000' if i == 124_999 else '1000000',1,'0','0','0']
            for i in range(124_979, 125_001)]

    def request(session, method, url, **kwargs):
        assert method == 'GET' and url.startswith('https://data-api.binance.vision/api/v3/')
        path = url.rsplit('/',1)[1]
        if path == 'time':
            data = {'serverTime': now}
        elif path == 'exchangeInfo':
            data = {'symbols': [{'symbol':'BTCUSDT','baseAsset':'BTC','quoteAsset':'USDT',
                                 'status':'TRADING','isSpotTradingAllowed':True}], 'rateLimits': []}
        else:
            assert path == 'klines'
            p = kwargs['params']
            data = [r for r in rows if p['startTime'] <= r[0] <= p['endTime']][:p['limit']]
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(data).encode()
        return response

    sent = []
    def post(token, method, payload):
        assert method == 'sendMessage'
        sent.append(payload)
        return 200, {'ok': True, 'result': {'message_id': len(sent)}}, None

    monkeypatch.setattr(requests.sessions.Session,'request',request)
    monkeypatch.setattr(telegram,'_post',post)
    monkeypatch.setattr(telegram,'_next_chat',{})
    monkeypatch.setattr(telegram,'_next_global',0.)
    monkeypatch.setattr(telegram,'_cooldown',0.)
    token = '123:' + 'X'*30
    key = Fernet.generate_key()
    recipients = [{'id':'fixture_fa','chat_id':'1000000001','language':'fa','admin':True},
                  {'id':'fixture_en','chat_id':'1000000002','language':'en','admin':False}]
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN',token)
    monkeypatch.setenv('TELEGRAM_RECIPIENTS_JSON',json.dumps(recipients))
    monkeypatch.setenv('STATE_ENCRYPTION_KEY',key.decode())
    config = Path(__file__).resolve().parents[2] / 'tests/fixtures/default_config.json'
    remote, local = tmp_path / 'remote.git', tmp_path / 'local'
    subprocess.run(['git','init','-q','--bare',str(remote)], check=True)
    subprocess.run(['git','init','-q',str(local)], check=True)
    subprocess.run(['git','-C',str(local),'remote','add','origin',str(remote)], check=True)
    monkeypatch.chdir(local)

    assert main.main(['--config',str(config),'--dry-run']) == 0
    assert sent == []
    assert subprocess.check_output(['git','-C',str(remote),'for-each-ref']) == b''
    assert main.main(['--config',str(config)]) == 0
    assert len(sent) == 2
    messages = {p['chat_id']:p['text'] for p in sent}
    assert 'هشدار افزایش حجم' in messages['1000000001']
    assert 'Volume increase alert' in messages['1000000002']
    assert all('+210%' in p['text'] and 'BTC/USDT' in p['text'] for p in sent)
    assert main.main(['--config',str(config)]) == 0
    assert len(sent) == 2

    tree = subprocess.check_output(['git','-C',str(remote),'ls-tree','--name-only','scanner-state'])
    assert tree == b'state.enc\n'
    encrypted = subprocess.check_output(['git','-C',str(remote),'show','scanner-state:state.enc'])
    assert b'BTCUSDT' not in encrypted and b'fixture_fa' not in encrypted
    state = decrypt(encrypted, Fernet(key))
    assert state['cursors'] == {'binance:spot:BTCUSDT:4h':target_close}
    assert not state['outbox']
    logs = capsys.readouterr().out
    assert all(x not in logs for x in [token,key.decode(),'1000000001','fixture_fa'])
