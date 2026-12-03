"""Validate the private recipient secret; never echo input in errors."""
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_ALIAS = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')
_CHAT = re.compile(r'[+-]?[0-9]+\Z')
_REQUIRED = {'id', 'chat_id', 'language', 'admin'}


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key')
        obj[key] = value
    return obj


def _validate_recipient(item):
    if not isinstance(item, dict) or not _REQUIRED <= item.keys() or item.keys() - (_REQUIRED | {'timezone'}):
        raise ValueError('invalid recipient')
    alias, chat, lang, admin = (item[k] for k in ('id', 'chat_id', 'language', 'admin'))
    if not isinstance(alias, str) or not _ALIAS.fullmatch(alias):
        raise ValueError('invalid alias')
    if not isinstance(chat, str) or not _CHAT.fullmatch(chat):
        raise ValueError('invalid chat')
    # Normalize signed decimal spellings for duplicate detection and pacing.
    chat = str(int(chat))
    if lang not in ('fa', 'en') or type(admin) is not bool:
        raise ValueError('invalid language/admin')
    zone = item.get('timezone', 'Asia/Tehran' if lang == 'fa' else 'UTC')
    if not isinstance(zone, str) or not zone:
        raise ValueError('invalid timezone')
    ZoneInfo(zone)
    return {'id': alias, 'chat_id': chat, 'language': lang, 'timezone': zone, 'admin': admin}


def load_recipients(raw_json: str) -> list[dict]:
    """Return normalized recipients or raise a fixed bilingual ValueError."""
    try:
        if not isinstance(raw_json, str):
            raise ValueError('invalid input')
        data = json.loads(raw_json, object_pairs_hook=_unique_object)
        if not isinstance(data, list) or not data:
            raise ValueError('invalid list')
        result = [_validate_recipient(item) for item in data]
        if len({r['id'] for r in result}) != len(result) or len({r['chat_id'] for r in result}) != len(result):
            raise ValueError('duplicate recipient')
        if not any(r['admin'] for r in result):
            raise ValueError('no admin')
        return result
    except (ValueError, TypeError, ZoneInfoNotFoundError, OSError, OverflowError, RecursionError):
        pass
    # Raise outside except: no retained JSONDecodeError context containing secret.
    raise ValueError('Invalid TELEGRAM_RECIPIENTS_JSON | تنظیمات دریافت‌کنندگان تلگرام نامعتبر است.')
