"""Local interactive discovery only. Run from repository root as a module."""
import getpass
import os
import sys
import warnings

from notifier.telegram import _post, _valid_token


def _chat_ids(updates):
    ids = set()
    if not isinstance(updates, list):
        raise ValueError('invalid updates')
    for update in updates:
        if not isinstance(update, dict):
            continue
        for key in ('message', 'edited_message', 'channel_post', 'edited_channel_post', 'my_chat_member'):
            obj = update.get(key)
            chat = obj.get('chat') if isinstance(obj, dict) else None
            if isinstance(chat, dict) and type(chat.get('id')) is int and chat['id'] != 0:
                ids.add(chat['id'])
    return sorted(ids)


def main():
    if any(os.getenv(k) for k in ('CI', 'GITHUB_ACTIONS')) or not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr)):
        print('Local interactive terminal only | فقط ترمینال تعاملی محلی', file=sys.stderr)
        return 1
    try:
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        if not token:
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                token = getpass.getpass('Bot token (hidden) | توکن ربات: ')
        if not _valid_token(token):
            raise ValueError('invalid token')
        status, data, _ = _post(token, 'getUpdates', {'timeout': 0, 'limit': 100})
        if status == 409 or (isinstance(data, dict) and data.get('error_code') == 409):
            print('Webhook or another poller conflict; stop it first. | تداخل وب‌هوک یا دریافت‌کننده دیگر؛ ابتدا آن را متوقف کنید.')
            return 1
        if status != 200 or not isinstance(data, dict) or data.get('ok') is not True:
            raise ValueError('invalid response')
        ids = _chat_ids(data.get('result'))
        if not ids:
            print('No pending chats; send /start or a group command. | پیامی پیدا نشد؛ Start یا دستور گروه را ارسال کنید.')
        else:
            print('PRIVATE — verify each ID locally; never publish. | خصوصی؛ شناسه‌ها را منتشر نکنید.')
            for chat in ids:
                print(chat)
        return 0
    except (Exception, KeyboardInterrupt):
        print('Discovery failed | دریافت شناسه ناموفق بود.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
