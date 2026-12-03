"""Git plumbing: only ciphertext enters the object database; never checkout state."""
import os
import re
import subprocess
import time
from .state import StateError, empty_state, encrypt, decrypt

REF = 'refs/heads/scanner-state'

class GitState:
    def __init__(self, f, repo='.', deadline=None):
        self.f = f
        self.repo = repo
        self.deadline = deadline if deadline is not None else time.monotonic()+1200
        self.head = None
        self.loaded = False
        self.last = None

    def git(self, *args, data=None, allowed=(0,)):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_AUTHOR_NAME='github-actions[bot]',
                   GIT_AUTHOR_EMAIL='41898282+github-actions[bot]@users.noreply.github.com',
                   GIT_COMMITTER_NAME='github-actions[bot]', GIT_COMMITTER_EMAIL='41898282+github-actions[bot]@users.noreply.github.com')
        for key in ('TELEGRAM_BOT_TOKEN','TELEGRAM_RECIPIENTS_JSON','STATE_ENCRYPTION_KEY'):
            env.pop(key,None)
        for key in list(env):
            if key.startswith(('GIT_TRACE','GIT_CURL_VERBOSE')):
                env.pop(key,None)
        try:
            left = self.deadline-time.monotonic()
            if left <= 0: raise StateError('deadline')
            p = subprocess.run(['git','-c','core.hooksPath=/dev/null',*args], cwd=self.repo, input=data,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=min(45,left))
        except (OSError, subprocess.TimeoutExpired):
            raise StateError('git unavailable') from None
        if p.returncode not in allowed:
            raise StateError('git operation failed')
        return p

    def remote_head(self):
        p = self.git('ls-remote','--exit-code','--refs','origin',REF,allowed=(0,2))
        if p.returncode == 2 and not p.stdout.strip(): return None
        m = re.fullmatch(rb'([0-9a-f]{40})\trefs/heads/scanner-state\n?',p.stdout)
        if p.returncode != 0 or not m: raise StateError('cannot confirm remote state')
        return m[1].decode()

    def load(self):
        self.head = self.remote_head()
        if self.head is None:
            s = empty_state()
        else:
            self.git('fetch','--no-tags','origin',REF)
            fetched = self.git('rev-parse','FETCH_HEAD').stdout.decode().strip()
            if fetched != self.head: raise StateError('state conflict')
            entries = self.git('ls-tree',self.head).stdout.splitlines()
            if not any(re.fullmatch(rb'100644 blob [0-9a-f]{40}\tstate.enc',x) for x in entries):
                raise StateError('state missing in existing branch')
            if any(not re.fullmatch(rb'100644 blob [0-9a-f]{40}\t(state.enc|README.md)',x) for x in entries):
                raise StateError('unexpected state branch content')
            s = decrypt(self.git('show',self.head+':state.enc').stdout,self.f)
        self.loaded = True
        from copy import deepcopy
        self.last = deepcopy(s) if self.head is not None else None
        return s

    def save(self,s):
        if not self.loaded: raise StateError('state not loaded')
        from copy import deepcopy
        if self.remote_head() != self.head: raise StateError('state conflict')
        if self.last == s: return
        blob = self.git('hash-object','-w','--stdin',data=encrypt(s,self.f)).stdout.strip()
        tree = self.git('mktree',data=b'100644 blob '+blob+b'\tstate.enc\n').stdout.strip().decode()
        args = ['commit-tree',tree,'-m','Update encrypted scanner state']
        if self.head: args += ['-p',self.head]
        commit = self.git(*args).stdout.decode().strip()
        # Non-force push is atomic and refuses competing divergent checkpoints.
        self.git('push','origin',commit+':'+REF)
        self.head = commit
        self.last = deepcopy(s)
