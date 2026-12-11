"""Item 1: LP flags clear only on proof (1a), one LP line (1b), no 'Vol 1h $0.00' (1c)."""
import sqlite3
import types

import b4_lp_verdict as LV
import b4_send
import b4_vol1h as V
from helpers import card, kill, row, set_flags, shadow, soft_rows

PNUT_POOLS = [
    {'dex': 'pump_fun_amm', 'liq_usd': 15300, 'locked_pct': 100.0},
    {'dex': 'meteoraDlmm', 'liq_usd': 1300, 'locked_pct': 0.0},
    {'dex': 'meteora_damm_v2', 'liq_usd': 800, 'locked_pct': 0.0},
]
RUGCHECK_PNUT = {'markets': [
    {'marketType': 'pump_fun_amm', 'lp': {'lpLockedPct': 100.0, 'baseUSD': 7650, 'quoteUSD': 7650}},
    {'marketType': 'meteoraDlmm', 'lp': {'lpLockedPct': 0.0, 'baseUSD': 650, 'quoteUSD': 650}},
    {'marketType': 'meteora_damm_v2', 'lp': {'lpLockedPct': 0.0, 'baseUSD': 400, 'quoteUSD': 400}},
]}


# ---------------------------------------------------------------- 1b
def test_pnut_one_lp_line_names_pumpfun():
    v = LV.lp_verdict(PNUT_POOLS, 'solana')
    assert v['state'] == 'partial'
    assert v['main_pool']['dex'] == 'pump_fun_amm'
    assert v['line'] == '⚠️ LP: main pool burned (pump.fun, by design) · 12% of liquidity in unlockable Meteora pools'
    assert '100% unlocked' not in v['line']
    assert v['unlocked_pct_weighted'] < 50                          # DLMM is unverifiable, not 0% locked
    assert [p['kind'] for p in v['pools']] == ['design', 'nolp', 'unlocked']






def test_majority_unlocked_keeps_rug_wording():
    v = LV.lp_verdict([{'dex': 'raydium', 'liq_usd': 8500, 'locked_pct': 0}, {'dex': 'raydium', 'liq_usd': 1500,
                                                                                'locked_pct': 100}])
    assert v['state'] == 'unlocked' and v['line'] == '⚠️ LP 85% unlocked — rug risk, size small'


def test_send_time_cleaner_removes_duplicate_lp_segments():
    t = card(6646)['text']
    assert '⚠️ LP unlocked (100%) · Single holder' in t
    out = LV.one_line(t)
    assert '⚠️ Single holder owns 26.7% (ex-LP)' in out
    assert out.count('⚠️ LP 100% unlocked — rug risk, size small') == 1
    assert 'LP unlocked (100%)' not in out
    d = card(6729)['text']
    out = LV.one_line(d)
    pn = out.split('$PNUT')[0].rsplit('\n\n', 1)[-1] + out.split('🟡 **$PNUT**')[1].split('\n\n')[0]
    assert pn.count('⚠️ LP') == 1 and 'LP notes' not in pn


def test_kill_file_byte_identical():
    t = card(6646)['text']
    assert b4_send.transform(t, row(t)) != t
    kill('LP_VERDICT_ONE_LINE')
    assert b4_send.transform(t, row(t)) == t
    assert LV.risk_flag({'lp_verdict': LV.lp_verdict(PNUT_POOLS)}) is None
    assert LV.attach({'x': 1}, RUGCHECK_PNUT) == {'x': 1}
    live, warns = LV.fix_alert_inputs({'lp_verdict': LV.lp_verdict(PNUT_POOLS)}, {'lp_locked_or_burned': 0}, ['LP notes: x'])
    assert live == {'lp_locked_or_burned': 0} and warns == ['LP notes: x']


# ---------------------------------------------------------------- 1a
def _tok(**kw):
    t = {'chain': 'robinhood', 'ca': '0xcal', 'ticker': 'CALYPSO', 'grade': 'B', 'mcap': 237700.0, 'flags': ['unlocked'],
         'source': 'pump'}
    t.update(kw)
    return t


def test_calypso_no_proof_no_clear():
    send, reason, proof = LV.clear_allowed(_tok(), [1, 3, 4], True, 240000, 237700)
    assert send is False and reason == 'no lock/burn proof'
    res = LV.soft_signal_review(_tok(), [1, 3, 4], {'ds': {'mcap': 240000}}, True, 'A', 'old card')
    assert res['would_send'] is False and res['live'] is False
    rec = shadow('lp_clear_proof')[0]
    assert rec['before']['would_send'] is True and rec['after']['would_send'] is False and rec['ticker'] == 'CALYPSO'


def test_uncx_and_pumpfun_proofs_clear():
    t = _tok(lp_event={'type': 'lock', 'locker': 'UNCX', 'months': 12})
    res = LV.soft_signal_review(t, [1], {'ds': {'mcap': 250000}}, True, 'A', None)
    assert res['would_send'] and 'UNCX' in res['would_card']
    t = _tok(chain='solana', ca='Xpump', ticker='PNUT', grade='C', flags=['unlocked'])
    res = LV.soft_signal_review(t, [3], {'ds': {'mcap': 250000, 'dexId': 'pump_fun_amm'}}, False, 'C', None)
    assert res['would_send']
    assert res['would_card'] == '⬆️ Flag cleared · $PNUT (SOL) · C→B · LP burned (pump.fun migration, by design)'








def test_log_rows_have_ticker():
    res = LV.soft_signal_review(_tok(), [1], {'ds': {}}, True, 'A', None)
    assert all(r['ticker'] for r in shadow('lp_clear_proof'))


# ---------------------------------------------------------------- 1c
def test_qepe_vol_na_not_zero():
    pump = card(6708)['text']
    out = V.fix_text(pump, row(pump))
    assert '| Vol | $212.8k 24h · n/a 1h |' in out and '0.0x' not in out and '$0.00' not in out
    dig = card(6729)['text']
    out = V.fix_text(dig, row(dig, source='report'))
    assert '📊 Vol 1h n/a · 24h $213k' in out and '$0.00' not in out
    assert out.replace('Vol 1h n/a', 'Vol 1h $0.00') == dig


def test_true_zero_and_estimates():
    t = '🟡 **$DED** · SOL\n⏱ 3d · SOL · MC $60k · ATH $90k (−33%) · Liq $9k (15%) · Vol 1h $0.00 · 24h $0\nNot financial advice.'
    assert 'Vol 1h $0 ·' in V.fix_text(t)
    assert V.resolve(0, 50_000, 212_800, m5=900, age_h=6) == (10_800, '~$10.8k est.')
    assert V.resolve(0, 50_000, 212_800, age_h=6) == (None, 'n/a')
    assert V.resolve(0, 0, 0, age_h=6) == (0.0, '$0')
    assert V.resolve(0, 0, 5000, age_h=6, gt_last_hour=1200)[1] == '$1.2k (GT)'
    kill('VOL1H_ZERO_FIX')
    p = card(6708)['text']
    assert V.fix_text(p) == p
