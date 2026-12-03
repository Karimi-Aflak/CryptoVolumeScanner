"""Offline checks of supplied documents only; not production code tests."""
import json
from pathlib import Path
import os
import pytest

ROOT = Path(os.environ.get('CVS_CONTRACT_ROOT', Path(__file__).resolve().parents[2]))


def load(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'),
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))


def test_exact_default_config():
    assert load('tests/fixtures/default_config.json') == dict(schema_version=1, exchange='binance', market='spot',
        quote_asset='USDT', timeframe='4h', lookback=20, increase_threshold_pct=100,
        min_average_quote_volume=100000, max_catchup_candles=120, enabled=True)


def test_schema_shape_and_required():
    schema = load('config.schema.json')
    assert schema['type'] == 'object'
    assert schema['additionalProperties'] is False
    assert set(schema['required']) == set(schema['properties']) == set(load('config.json'))
    assert len(schema['required']) == len(set(schema['required']))


@pytest.mark.parametrize('name,value', [('schema_version',1),('exchange','binance'),('market','spot'),('quote_asset','USDT')])
def test_fixed_fields(name, value):
    assert load('config.schema.json')['properties'][name]['const'] == value


def test_timeframes():
    assert set(load('config.schema.json')['properties']['timeframe']['enum']) == {'1h','4h','8h','12h','1d','1w'}


@pytest.mark.parametrize('field,kind,lo,hi', [
    ('lookback','integer',1,500), ('increase_threshold_pct','number',0,100000),
    ('min_average_quote_volume','number',0,10**12), ('max_catchup_candles','integer',1,500)])
def test_numeric_bounds(field, kind, lo, hi):
    p = load('config.schema.json')['properties'][field]
    assert (p['type'], p['minimum'], p['maximum']) == (kind,lo,hi)
    assert lo <= load('config.json')[field] <= hi


def test_enabled_boolean():
    assert load('config.schema.json')['properties']['enabled']['type'] == 'boolean'
    assert type(load('config.json')['enabled']) is bool


def test_no_schedule_or_secrets_in_config():
    keys = set(load('config.json')) | set(load('config.schema.json')['properties'])
    assert not keys & {'cron','schedule','token','chat_id','TELEGRAM_BOT_TOKEN','TELEGRAM_RECIPIENTS_JSON','STATE_ENCRYPTION_KEY'}
