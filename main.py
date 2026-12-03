"""CLI; public logs contain only fixed bilingual text and aggregate counts."""
import argparse
import os
import re
import time
from runtime.state import load_config,cipher
from runtime.runner import Runner
from runtime.git_state import GitState


def main(argv=None):
    p=argparse.ArgumentParser(description='CryptoVolumeScanner / اسکنر حجم')
    p.add_argument('--config',default='config.json')
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--dry-run',action='store_true')
    modes.add_argument('--test-notification',action='store_true')
    args=p.parse_args(argv)
    try:
        c=load_config(args.config)
        if not c['enabled'] and not (args.dry_run or args.test_notification):
            print('Disabled / غیرفعال'); return 0
        deadline=time.monotonic()+20*60
        if args.dry_run:
            from scanner.engine import scan
            runner=Runner(scan,None,None,[],None,deadline=deadline)
            rc=runner.dry_run(c)
        else:
            from notifier.recipients import load_recipients
            from notifier import telegram
            token=os.environ.get('TELEGRAM_BOT_TOKEN','')
            if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]{20,}',token): raise ValueError('invalid token')
            recipients=load_recipients(os.environ.get('TELEGRAM_RECIPIENTS_JSON',''))
            if args.test_notification:
                runner=Runner(None,telegram,None,recipients,token,deadline=deadline)
                rc=runner.test_notification()
            else:
                from scanner.engine import scan
                try:
                    f=cipher(os.environ.get('STATE_ENCRYPTION_KEY',''))
                except Exception:
                    Runner(None,telegram,None,recipients,token,deadline=deadline).best_effort_error(c['timeframe'])
                    raise
                runner=Runner(scan,telegram,GitState(f,deadline=deadline),recipients,token,deadline=deadline)
                rc=runner.run(c)
        print('Summary / خلاصه:', ' '.join(f'{k}={v}' for k,v in runner.summary.items()))
        print('Success / موفق' if rc==0 else 'Failure / خطا')
        return rc
    except Exception:
        print('Configuration, credentials or runtime failed / خطای تنظیمات، اسرار یا اجرا')
        return 1

if __name__=='__main__':
    raise SystemExit(main())
