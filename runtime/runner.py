"""Durable outbox orchestration. Dependencies are injected for offline tests."""
from copy import deepcopy
import json
import time
from .state import StateError, empty_state

DAY = 86400000
TERMINAL = 2**63-1
ISSUE_CODES = {'API_UNAVAILABLE','RATE_LIMITED','ACCESS_DENIED','INVALID_DATA','DATA_GAP','BACKLOG_PENDING','INTERNAL_ERROR'}


def issue(timeframe, detail='runtime operation failed'):
    return {'code':'INTERNAL_ERROR','symbol':None,'timeframe':timeframe,'retryable':True,'detail':detail}


def issue_key(i):
    return json.dumps([i['code'],i['symbol'],i['timeframe']],separators=(',',':'))


def call_delivery(fn,*args,**kwargs):
    try:
        r = fn(*args,**kwargs)
        if type(r['ok']) is bool and type(r['retryable']) is bool and isinstance(r['code'],str):
            return r
    except Exception:
        pass
    return {'ok':False,'retryable':True,'code':'UNKNOWN'}


class Runner:
    def __init__(self, scan, notifier, store, recipients, token, *, now=None, deadline=None):
        self.scan,self.notifier,self.store = scan,notifier,store
        self.recipients = {r['id']:r for r in recipients}
        self.admins = {k:r for k,r in self.recipients.items() if r['admin']}
        self.token = token
        self.now = now or (lambda: int(time.time()*1000))
        self.deadline = deadline if deadline is not None else time.monotonic()+1200
        self.summary = {'alerts':0,'delivered':0,'pending':0,'issues':0,'admin_failed':0}

    def check_time(self):
        if time.monotonic() >= self.deadline: raise StateError('runtime deadline')

    def checkpoint(self,s):
        self.check_time()
        self.store.save(s)

    def best_effort_error(self,tf):
        for r in self.admins.values():
            if time.monotonic() >= self.deadline: break
            call_delivery(self.notifier.send_issue,issue(tf),r,self.token)

    def scan_result(self,config,cursors):
        self.check_time()
        try:
            r = self.scan(config,deepcopy(cursors))
            if set(r) != {'alerts','cursor_updates','issues','stats'}: raise ValueError
            if not isinstance(r['alerts'],list) or not isinstance(r['cursor_updates'],dict) or not isinstance(r['issues'],list) or not isinstance(r['stats'],dict): raise ValueError
            if any(i['code'] not in ISSUE_CODES or i['timeframe'] != config['timeframe'] for i in r['issues']): raise ValueError
            if any(type(v) is not int or v < cursors.get(k,0) or not k.endswith(':'+config['timeframe']) for k,v in r['cursor_updates'].items()): raise ValueError
            if any(a['close_time_ms'] > r['cursor_updates'].get('binance:spot:'+a['symbol']+':'+a['timeframe'],-1) for a in r['alerts']): raise ValueError
            # Fatal discovery issue with no successful updates is normal; trust scanner's contiguous partial updates.
            return r
        except Exception:
            return {'alerts':[],'cursor_updates':{},'issues':[issue(config['timeframe'])],'stats':{}}

    def dry_run(self,config):
        r = self.scan_result(config,{})
        self.summary.update(alerts=len(r['alerts']),issues=len(r['issues']))
        return int(any(i['code']!='BACKLOG_PENDING' for i in r['issues']))

    def test_notification(self):
        failed = False
        for r in self.recipients.values():
            self.check_time()
            result = call_delivery(self.notifier.send_test,r,self.token)
            self.summary['delivered'] += int(result['ok'])
            failed |= not result['ok']
        return int(failed)

    def reconcile(self,s,now):
        for eid,row in list(s['outbox'].items()):
            for a in list(row['pending']):
                if a not in self.recipients: self.remove(row,a)
            if not row['pending']: del s['outbox'][eid]
        for eid, row in list(s['recent_delivered'].items()):
            row = {a:t for a,t in row.items() if t >= now-30*DAY}
            if row: s['recent_delivered'][eid]=row
            else: del s['recent_delivered'][eid]
        for row in s['issues'].values():
            row['sent'] = {a:t for a,t in row['sent'].items() if a in self.admins}
            row['recovery_pending'] = [a for a in row['recovery_pending'] if a in self.admins]
            row['terminal'] = [a for a in row['terminal'] if a in self.admins]

    @staticmethod
    def remove(row,a):
        row['pending'].remove(a)
        del row['attempts'][a]; del row['next_retry_ms'][a]

    def enqueue(self,s,r):
        for a in r['alerts']:
            eid=a['event_id']
            if eid in s['outbox'] or eid in s['recent_delivered']: continue
            ids=list(self.recipients)
            if ids: s['outbox'][eid]={'alert':deepcopy(a),'pending':ids,'attempts':dict.fromkeys(ids,0),'next_retry_ms':dict.fromkeys(ids,0)}
        s['cursors'].update(r['cursor_updates'])

    def update_issues(self,s,r,tf,now):
        active = {issue_key(i):i for i in r['issues'] if i['code']!='BACKLOG_PENDING'}
        for k,i in active.items():
            row=s['issues'].setdefault(k,{'issue':i,'active':True,'sent':{},'recovery_pending':[],'terminal':[],'last_seen_ms':now})
            if not row['active']:
                row['sent']={}
                row['terminal']=[]
            row.update(issue=i,active=True,recovery_pending=[],last_seen_ms=now)
        for k,row in s['issues'].items():
            if k in active or k.startswith('delivery:') or not row['active']: continue
            i=row['issue']; symbol=i['symbol']
            if i['timeframe']!=tf: continue
            if any(x['symbol'] is None or symbol is None or x['symbol']==symbol for x in active.values()): continue
            # Cursor update proves that an affected symbol was evaluated this run.
            # For global outage require actual discovery and evaluation evidence.
            proven = (('binance:spot:'+symbol+':'+tf in r['cursor_updates']) if symbol is not None
                      else bool(r['stats'].get('symbols_discovered',0) and r['stats'].get('symbols_processed',0)))
            if proven: self.recover(row,now)

    @staticmethod
    def recover(row,now):
        row['active']=False
        row['recovery_pending']=list(row['sent'])
        row['terminal']=[a for a in row['terminal'] if a in row['recovery_pending']]
        row['last_seen_ms']=now

    def deliver(self,s):
        failed=False
        for eid,row in sorted(s['outbox'].items(),key=lambda x:(x[1]['alert']['close_time_ms'],x[1]['alert']['symbol'])):
            for a in list(row['pending']):
                self.check_time()
                if row['next_retry_ms'][a] > self.now():
                    failed=True; continue
                result=call_delivery(self.notifier.send_alert,row['alert'],self.recipients[a],self.token)
                now=self.now()
                if result['ok']:
                    s['recent_delivered'].setdefault(eid,{})[a]=now
                    self.remove(row,a)
                    self.summary['delivered']+=1
                else:
                    failed=True
                    row['attempts'][a]+=1
                    row['next_retry_ms'][a]=(TERMINAL if not result['retryable'] else now+min(DAY,60000*2**min(row['attempts'][a]-1,10)))
                if not row['pending']: del s['outbox'][eid]
                self.checkpoint(s)  # acknowledge each recipient independently
        return failed

    def delivery_issue(self,s,tf,now):
        # One generic aggregate (not recipient identifiers) across timeframes.
        problem=any(row['attempts'][a]>=2 or row['next_retry_ms'][a]==TERMINAL for row in s['outbox'].values() for a in row['pending'])
        k='delivery:aggregate'
        if problem:
            i=issue(tf,'notification delivery requires attention')
            row=s['issues'].setdefault(k,{'issue':i,'active':True,'sent':{},'recovery_pending':[],'terminal':[],'last_seen_ms':now})
            if not row['active']:
                row['sent']={}
                row['terminal']=[]
            row.update(active=True,recovery_pending=[],last_seen_ms=now)
        elif k in s['issues'] and s['issues'][k]['active'] and not s['outbox']:
            self.recover(s['issues'][k],now)

    def notify_admins(self,s):
        # At most one message per code/timeframe/status per admin, with a generic
        # symbol-null representative when multiple scopes are coalesced.
        failed=False
        for a,admin in self.admins.items():
            groups={}
            now=self.now()
            for k,row in s['issues'].items():
                recovered=not row['active']
                due = (a in row['recovery_pending'] if recovered else a not in row['sent'] or now-row['sent'][a]>=DAY)
                if due and a in row['terminal']:
                    failed=True; self.summary['admin_failed']+=1
                    continue
                if due:
                    i=row['issue']; groups.setdefault((i['code'],i['timeframe'],recovered,k.startswith('delivery:')),[]).append(row)
            for (_,_,recovered,_),rows in groups.items():
                self.check_time()
                i=deepcopy(rows[0]['issue'])
                if len(rows)>1: i.update(symbol=None,detail='multiple affected scopes')
                result=call_delivery(self.notifier.send_issue,i,admin,self.token,recovered=recovered)
                if result['ok']:
                    for row in rows:
                        if recovered: row['recovery_pending'].remove(a)
                        else: row['sent'][a]=self.now()
                    self.checkpoint(s)
                else:
                    failed=True; self.summary['admin_failed']+=1
                    if not result['retryable']:
                        for row in rows:
                            if a not in row['terminal']: row['terminal'].append(a)
                        self.checkpoint(s)
        for k,row in list(s['issues'].items()):
            if not row['active'] and not row['recovery_pending']: del s['issues'][k]
        self.checkpoint(s)
        return failed

    def run(self,config):
        if not config['enabled']: return 0
        tf=config['timeframe']
        try:
            s=self.store.load()
            self.reconcile(s,self.now())
            r=self.scan_result(config,s['cursors'])
            self.summary.update(alerts=len(r['alerts']),issues=len(r['issues']))
            self.enqueue(s,r)
            self.update_issues(s,r,tf,self.now())
            self.checkpoint(s)  # cursors + outbox + issue records committed before sending
            delivery_failed=self.deliver(s)
            self.delivery_issue(s,tf,self.now())
            self.checkpoint(s)
            admin_failed=self.notify_admins(s)
            self.summary['pending']=sum(len(x['pending']) for x in s['outbox'].values())
            return int(delivery_failed or admin_failed or any(i['code']!='BACKLOG_PENDING' for i in r['issues']))
        except Exception:
            self.best_effort_error(tf)
            return 1
