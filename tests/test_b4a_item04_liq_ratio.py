"""Item 4: LP/MC flag both ways."""
import b4_liq_ratio as LR
from helpers import card, row, set_flags, shadow


def test_high_ratio_exempt_young_and_flags_old():
    assert LR.line(178_000, 100_000, age_h=40 / 60) == (None, None)
    k, t = LR.line(178_000, 100_000, age_h=30)
    assert k == 'high' and t == '⚠️ Liq 178% of MC — lookalike/thin-float sign, check the CA'
    assert LR.line(178_000, 100_000, age_h=10, pump=True) == (None, None)


def test_thin_pools():
    k, t = LR.line(190_600, 9_100_000, age_h=74)                # ACR: max size ~$2.95k
    assert k == 'thin' and t == '⚠️ Thin pool: ~$2.95k per trade for 3% slippage — size small'
    k, t = LR.line(175_000, 70_000_000, age_h=2900)             # PONS-like
    assert k == 'thin'
    assert LR.line(2_000_000, 27_000_000, age_h=9000) == (None, None)


def test_send_time_shadow_then_live():
    t = card(6792)['text']                                      # ACR floor card
    assert LR.review_text(t, row(t, source='floor')) == t
    rec = shadow('liq_ratio')
    assert rec and rec[0]['reason'] == 'thin' and rec[0]['ticker'] == 'ACR' and rec[0]['screen_flag'] is True
    set_flags(LIQ_RATIO_LIVE=1)
    out = LR.review_text(t, row(t, source='floor'))
    lines = out.split('\n')
    i = next(i for i, l in enumerate(lines) if '[ACR]' in l)
    assert lines[i + 1] == '⚠️ Thin pool: ~$2.95k per trade for 3% slippage — size small'


def test_merges_with_b3_thin_line():
    set_flags(LIQ_RATIO_LIVE=1)
    t = ('📈 x · 1 token\n\n**🟡 C · [AAA](https://dexscreener.com/solana/abc) · SOL · x**\n⚠️ Thin liquidity: $4k (2% of mcap)\n'
         '⏱ 3d · SOL · MC $200k · ATH $300k (−33%) · Liq $4k (2% of mcap) · Vol 1h $1k · 24h $9k\nNot financial advice.')
    out = LR.review_text(t, row(t))
    assert out.count('⚠️ Thin') == 1 and '⚠️ Thin pool: ~$62 per trade' in out


def test_young_exempt_is_logged_with_tag():
    """ADDENDUM 11 Dec: pools < 2 h pass the >80% flag; every exempted card is logged lpmc_young_exempt=true."""
    def mk(age):
        return ('📈 x · 1 token\n\n**🟡 C · [YNG](https://dexscreener.com/solana/abc) · SOL · x**\n'
                '⏱ %s · SOL · MC $100k · ATH $120k (−17%%) · Liq $178k (178%% of mcap) · Vol 1h $1k · 24h $9k\n'
                'Not financial advice.' % age)
    t = mk('40m')
    assert LR.review_text(t, row(t)) == t
    rec = shadow('liq_ratio')
    assert rec and rec[-1]['lpmc_young_exempt'] is True and rec[-1]['after'] is None
    t2 = mk('30h')
    assert LR.review_text(t2, row(t2)) == t2                   # shadow: card unchanged
    rec = shadow('liq_ratio')
    assert rec[-1]['reason'] == 'high' and rec[-1]['lpmc_young_exempt'] is False
