"""Item 2: a stop within 1% of the entry is invalid."""
import importlib
import json
import os
import shutil
import sys

import pytest

import b4_stop
from helpers import ROOT, fixture_path, kill, set_flags, shadow


def _pkg(tmp_path, name, rules_src):
    d = tmp_path / name
    d.mkdir()
    (d / '__init__.py').write_text('')
    shutil.copy(rules_src, d / 'rules.py')
    shutil.copy(fixture_path('tradeplan_features_head.py'), d / 'features.py')
    with open(fixture_path('ref_dexscreen_tradeplan_config.json')) as f:
        cfg = json.load(f)['tradeplan']
    (d / 'config.py').write_text('def config():\n    return %r\n' % cfg)
    sys.path.insert(0, str(tmp_path))
    try:
        mod = importlib.import_module(name + '.rules')
        feat = importlib.import_module(name + '.features')
    finally:
        sys.path.remove(str(tmp_path))
    return mod, feat


@pytest.fixture
def tp(tmp_path):
    new, F = _pkg(tmp_path, 'tp_new_%d' % id(tmp_path), os.path.join(ROOT, 'tradeplan_rules.py'))
    old, _ = _pkg(tmp_path, 'tp_old_%d' % id(tmp_path), fixture_path('ref_dexscreen_tradeplan_rules.py'))
    return new, old, F


def _f(F, **kw):
    base = dict(source='pump', letter='B', mcap=200_300, liq=50_000, support=199_900, resistance=240_000,
                buy_share_usd=0.7, trend='rising', trend_1h='rising', trigger_tf='1h', pullback_pct=10.0,
                state='Bouncing off support', vol1h_vs_4h=1.5, ticker=None)
    base.update(kw)
    base.pop('ticker')
    return F.AlertFeatures(**base)




def test_no_timeframe_invented():
    set_flags(STOP_BUFFER_LIVE=1)
    s, why, inv = b4_stop.validate(200_300, 199_900, {'support': 199_900})
    assert inv == 'Invalidate below support $199.9k'


def test_pnut_ideas_stop_valid():
    assert b4_stop.validate(27_420_000, 27_090_000, {'support': 27_090_000}) == (27_090_000, None, None)






