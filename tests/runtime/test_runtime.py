import copy
import json
import subprocess
import types
import sys
from pathlib import Path
import pytest
from cryptography.fernet import Fernet
from runtime.state import load_config, cipher, empty_state, encrypt, decrypt, StateError
from runtime.git_state import GitState, REF
from runtime.runner import Runner, DAY, TERMINAL
import main

C={'schema_version':1,'exchange':'binance','market':'spot','quote_asset':'USDT','timeframe':'4h','lookback':20,'increase_threshold_pct':100,'min_average_quote_volume':100000,'max_catchup_candles':120,'enabled':True}
K='binance:spot:BTCUSDT:4h'
R=[{'id':'a','chat_id':'123','language':'en','timezone':'UTC','admin':True},{'id':'b','chat_id':'456','language':'fa','timezone':'Asia/Tehran','admin':False}]
OK={'ok':True,'retryable':False,'code':'OK'}
FAIL={'ok':False,'retryable':True,'code':'NETWORK'}
STOP={'ok':False,'retryable':False,'code':'FORBIDDEN'}
I={'code':'API_UNAVAILABLE','symbol':'BTCUSDT','timeframe':'4h','retryable':True,'detail':'market data request failed'}

def alert(n):
    return {'event_id':f'{K}:{n}','exchange':'binance','market':'spot','symbol':'BTCUSDT','base_asset':'BTC','quote_asset':'USDT','timeframe':'4h','open_time_ms':n-1,'close_time_ms':n,'lookback':20,'average_quote_volume':'100000','quote_volume':'300000','increase_pct':'200','volume_ratio':'3','chart_url':'https://www.tradingview.com/chart/?symbol=BINANCE%3ABTCUSDT'}

def result(ns=(),issues=(),advance=None):
    return {'alerts':[alert(n) for n in ns],'cursor_updates':{K:advance if advance is not None else max(ns)} if ns or advance is not None else {},'issues':list(issues),'stats':{'symbols_discovered':1,'symbols_processed':int(bool(ns) or advance is not None),'candles_evaluated':len(ns),'alerts_found':len(ns),'skipped_low_volume':0,'skipped_insufficient_history':0,'skipped_zero_mean':0,'symbols_failed':len(issues)}}

class Store:
    def __init__(self): self.s=empty_state(); self.history=[]; self.crash_at=None
    def load(self): return copy.deepcopy(self.s)
    def save(self,s):
        if self.crash_at==len(self.history): raise StateError('crash')
        self.s=copy.deepcopy(s); self.history.append(self.s)

class Note:
    def __init__(self,store): self.store=store; self.calls=[]; self.errors=[]; self.responses={}; self.issue_response=OK
    def send_alert(self,a,r,t):
        assert a['event_id'] in self.store.s['outbox'] and r['id'] in self.store.s['outbox'][a['event_id']]['pending']
        assert self.store.s['cursors'][K]>=a['close_time_ms']
        self.calls.append((a['event_id'],r['id'])); return self.responses.get(r['id'],OK)
    def send_issue(self,i,r,t,*,recovered=False): self.errors.append((i,r['id'],recovered)); return self.issue_response
    def send_test(self,r,t): self.calls.append(r['id']); return OK

def run(s,n,sc,now=100*DAY,rec=R,config=C):
    return Runner(sc,n,s,rec,'dummy',now=lambda:now).run(config)

@pytest.mark.parametrize('key,value',[('lookback',True),('lookback',1.5),('enabled',1),('schema_version',True),('increase_threshold_pct',float('nan')),('min_average_quote_volume',float('inf')),('extra',1),('timeframe','5m')])
def test_invalid_config(tmp_path,key,value):
    p=tmp_path/'c';p.write_text(json.dumps(dict(C,**{key:value})))
    with pytest.raises(ValueError):load_config(p)

def test_numeric_schema(tmp_path):
    p=tmp_path/'c'; p.write_text(json.dumps(dict(C,lookback=20.0,increase_threshold_pct=2.5)))
    assert load_config(p)['lookback']==20 and type(load_config(p)['lookback']) is int
    p.write_text('{"enabled":true,"enabled":false}')
    with pytest.raises(ValueError):load_config(p)

def test_crypto():
    f=cipher(Fernet.generate_key().decode()); s=empty_state();s['cursors'][K]=123
    raw=encrypt(s,f);assert K.encode() not in raw and decrypt(raw,f)==s
    for data,key in [(b'garbage',f),(raw,Fernet(Fernet.generate_key()))]:
        with pytest.raises(StateError):decrypt(data,key)
    with pytest.raises(StateError):cipher('bad')
    with pytest.raises(StateError):decrypt(f.encrypt(b'{}'),f)

def test_first_repeat_catchup():
    s=Store();n=Note(s)
    assert run(s,n,lambda c,cur:result([100]) if not cur else result())==0
    assert run(s,n,lambda c,cur:result() if cur[K]==100 else None)==0
    assert len(n.calls)==2
    assert run(s,n,lambda c,cur:result([200,300]) if cur[K]==100 else None)==0
    assert s.s['cursors'][K]==300 and len(n.calls)==6 and not s.s['outbox']

def test_partial_delivery_retry_and_change():
    s=Store();n=Note(s);n.responses['b']=FAIL
    assert run(s,n,lambda *_:result([100]))==1
    assert s.s['outbox'][f'{K}:100']['pending']==['b']
    n.responses['b']=OK;n.calls.clear()
    assert run(s,n,lambda *_:result(),now=101*DAY,rec=R+[dict(R[1],id='c',chat_id='789')])==0
    assert n.calls==[(f'{K}:100','b')]
    n.responses['b']=FAIL
    assert run(s,n,lambda *_:result([200]),now=102*DAY)==1
    assert run(s,n,lambda *_:result(),now=103*DAY,rec=R[:1])==0
    assert not s.s['outbox']

def test_terminal_and_recovery():
    s=Store();n=Note(s);n.responses['b']=STOP
    assert run(s,n,lambda *_:result([100]))==1
    assert s.s['outbox'][f'{K}:100']['next_retry_ms']['b']==TERMINAL
    assert len(n.errors)==1
    assert run(s,n,lambda *_:result(),now=100*DAY+1000)==1
    assert len(n.calls)==2 and len(n.errors)==1
    assert run(s,n,lambda *_:result(),now=101*DAY,rec=R[:1])==0
    assert n.errors[-1][2] is True

def test_crash_before_and_after_send():
    s=Store();n=Note(s);s.crash_at=0
    assert run(s,n,lambda *_:result([100]))==1 and not n.calls
    s.crash_at=1
    assert run(s,n,lambda *_:result([100]))==1 and len(n.calls)==1
    s.crash_at=None
    assert run(s,n,lambda *_:result())==0
    assert n.calls.count((f'{K}:100','a'))==2 # intentional ambiguous crash duplicate

def test_partial_scan_throttle_and_recovery():
    s=Store();n=Note(s)
    assert run(s,n,lambda *_:result([100],[I]))==1
    assert s.s['cursors'][K]==100 and len(n.errors)==1
    assert run(s,n,lambda *_:result(issues=[I]),now=100*DAY+100)==1
    assert len(n.errors)==1 and s.s['cursors'][K]==100
    assert run(s,n,lambda *_:result(issues=[I]),now=101*DAY)==1
    assert len(n.errors)==2
    assert run(s,n,lambda *_:result(),now=102*DAY)==0
    assert len(n.errors)==3 and n.errors[-1][2] is False # daily reminder, not recovery
    assert run(s,n,lambda *_:result(advance=200),now=103*DAY)==0
    assert n.errors[-1][2] is True and not s.s['issues']

def test_coalesce_and_retry_admin():
    s=Store();n=Note(s);n.issue_response=FAIL
    issues=[I,dict(I,symbol='ETHUSDT')]
    assert run(s,n,lambda *_:result(issues=issues))==1
    assert len(n.errors)==1 and n.errors[0][0]['symbol'] is None
    n.issue_response=OK
    assert run(s,n,lambda *_:result(issues=issues),now=100*DAY+1)==1
    assert len(n.errors)==2

def test_disabled_dry_test_and_backlog():
    s=Store();n=Note(s)
    def fail(*_): pytest.fail('must not scan')
    assert run(s,n,fail,config=dict(C,enabled=False))==0
    r=Runner(lambda *_:result([100]),n,s,R,'dummy')
    assert r.dry_run(C)==0 and not s.history and not n.calls
    assert r.test_notification()==0 and n.calls==['a','b'] and not s.history
    assert run(s,n,lambda *_:result(issues=[dict(I,code='BACKLOG_PENDING')]))==0
    assert not n.errors

def git(repo,*args):
    return subprocess.run(['git',*args],cwd=repo,check=True,capture_output=True).stdout

@pytest.fixture
def repos(tmp_path):
    remote=tmp_path/'remote';remote.mkdir();git(remote,'init','--bare')
    local=tmp_path/'local';local.mkdir();git(local,'init');git(local,'remote','add','origin',str(remote))
    return remote,local

def test_git_persist_conflict_corrupt(repos):
    remote,local=repos;f=Fernet(Fernet.generate_key())
    a=GitState(f,local);s=a.load();assert s==empty_state();a.save(s)
    b=GitState(f,local);assert b.load()==s
    s['cursors'][K]=100;a.save(s)
    with pytest.raises(StateError):b.save(empty_state())
    c=GitState(f,local);assert c.load()==s
    assert git(remote,'ls-tree','--name-only',REF).strip()==b'state.enc'
    assert K.encode() not in git(remote,'show',REF+':state.enc')
    with pytest.raises(StateError):GitState(Fernet(Fernet.generate_key()),local).load()
    # inject corrupt ciphertext on local bare fixture (no network)
    blob=subprocess.run(['git','hash-object','-w','--stdin'],cwd=local,input=b'corrupt',check=True,capture_output=True).stdout.strip()
    tree=subprocess.run(['git','mktree'],cwd=local,input=b'100644 blob '+blob+b'\tstate.enc\n',check=True,capture_output=True).stdout.strip().decode()
    commit=git(local,'-c','user.name=Test','-c','user.email=test@example.invalid','commit-tree',tree,'-p',a.head,'-m','test').strip().decode()
    git(local,'push','origin',commit+':'+REF)
    with pytest.raises(StateError):GitState(f,local).load()

def test_git_network_failure_not_bootstrap(repos):
    _,local=repos;git(local,'remote','set-url','origin',str(local/'missing'))
    with pytest.raises(StateError):GitState(Fernet(Fernet.generate_key()),local).load()

def test_cli_modes_and_secrets(monkeypatch,tmp_path,capsys):
    p=tmp_path/'config.json';p.write_text(json.dumps(C)); calls=[]
    scanner=types.ModuleType('scanner.engine');scanner.scan=lambda *_:calls.append('scan') or result()
    telegram=types.ModuleType('notifier.telegram');telegram.send_test=lambda *_:calls.append('test') or OK;telegram.send_issue=lambda *_:OK
    recipients=types.ModuleType('notifier.recipients');recipients.load_recipients=lambda raw:R if raw=='dummy' else (_ for _ in ()).throw(ValueError())
    for key,mod in [('scanner',types.ModuleType('scanner')),('scanner.engine',scanner),('notifier',types.ModuleType('notifier')),('notifier.telegram',telegram),('notifier.recipients',recipients)]:monkeypatch.setitem(sys.modules,key,mod)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN','invalid-private-value');monkeypatch.setenv('TELEGRAM_RECIPIENTS_JSON','dummy')
    args=['--config',str(p)]
    assert main.main(args)==1 and calls==[]
    assert main.main(args+['--dry-run'])==0 and calls==['scan']
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN','123:'+('x'*35));monkeypatch.setenv('STATE_ENCRYPTION_KEY','invalid')
    assert main.main(args)==1 and calls==['scan']
    assert main.main(args+['--test-notification'])==0 and calls==['scan','test','test']
    p.write_text(json.dumps(dict(C,enabled=False)))
    assert main.main(args)==0
    assert 'invalid-private-value' not in capsys.readouterr().out

def test_workflow_structure():
    # Optional test-only PyYAML, not a production dependency.
    yaml=pytest.importorskip('yaml');p=Path(__file__).resolve().parents[2]/'.github/workflows/scanner.yml';w=yaml.safe_load(p.read_text())
    assert set(w['on'])=={'schedule','workflow_dispatch'}
    assert w['on']['schedule']==[{'cron':'12 0,8,16 * * *'}]
    assert w['concurrency']['cancel-in-progress'] is False
    j=w['jobs']['scanner'];assert j['permissions']=={'contents':'write'} and j['runs-on']=='ubuntu-latest'
    import re
    assert all(re.fullmatch(r'actions/[a-z-]+@[0-9a-f]{40}',s['uses']) for s in j['steps'] if 'uses' in s)
    d=w['jobs']['diagnostics'];assert d['permissions']=={'contents':'read'}
    assert not next(s for s in d['steps'] if s.get('name')=='Dry run').get('env')

def test_fresh_git_runner_and_missing_file(repos,tmp_path):
    remote,local=repos;f=Fernet(Fernet.generate_key());a=GitState(f,local)
    s=a.load();s['cursors'][K]=100;a.save(s)
    fresh=tmp_path/'fresh';fresh.mkdir();git(fresh,'init');git(fresh,'remote','add','origin',str(remote))
    b=GitState(f,fresh);assert b.load()==s
    tree=subprocess.run(['git','mktree'],cwd=fresh,input=b'',check=True,capture_output=True).stdout.strip().decode()
    commit=git(fresh,'-c','user.name=Test','-c','user.email=test@example.invalid','commit-tree',tree,'-p',b.head,'-m','test').strip().decode()
    git(fresh,'push','origin',commit+':'+REF)
    with pytest.raises(StateError):GitState(f,fresh).load()


def test_retry_backoff_and_repeated_failure():
    s=Store();n=Note(s);n.responses['b']=FAIL
    assert run(s,n,lambda *_:result([100]))==1
    assert run(s,n,lambda *_:result(),now=100*DAY+1)==1 and len(n.calls)==2
    assert run(s,n,lambda *_:result(),now=100*DAY+60000)==1 and len(n.calls)==3
    assert len(n.errors)==1


def test_deadline_and_scan_exception():
    s=Store();n=Note(s)
    def fail(*_):raise RuntimeError('private diagnostic')
    assert run(s,n,fail)==1 and not s.s['cursors'] and len(n.errors)==1
    r=Runner(lambda *_:result([100]),n,s,R,'dummy',deadline=0)
    assert r.run(C)==1 and not n.calls

def test_admin_terminal_not_retried():
    s=Store();n=Note(s);n.issue_response=STOP
    assert run(s,n,lambda *_:result(issues=[I]))==1 and len(n.errors)==1
    assert run(s,n,lambda *_:result(issues=[I]),now=101*DAY)==1 and len(n.errors)==1


def test_retention_and_duplicate_event():
    s=Store();n=Note(s)
    assert run(s,n,lambda *_:result([100]))==0
    assert run(s,n,lambda *_:result([100]),now=101*DAY)==0 and len(n.calls)==2
    assert run(s,n,lambda *_:result(),now=131*DAY)==0 and not s.s['recent_delivered']
