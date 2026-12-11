"""Item 13 (addendum): support-zone reversal false positive (SUPPORT_BOUNCE_V2 shadow by default)."""
import b3_support_bounce as SB
from helpers import set_flags, shadow

H4 = 4 * 3600
T0 = 1_765_000_000


def c(i, o, h, l, cl, v=1000):
    return [T0 + i * H4, o, h, l, cl, v]


def con_case():
    """CON 10 Dec: ~$1.5M on 9 Dec straight up to ~$2.9M in a few 4h candles, through the old $2.44M-$2.56M range."""
    pre = [c(i, 1.50, 1.53, 1.47, 1.51) for i in range(10)]
    run = [c(10, 1.51, 1.75, 1.50, 1.72), c(11, 1.72, 2.05, 1.70, 2.00), c(12, 2.00, 2.30, 1.98, 2.25),
           c(13, 2.25, 2.62, 2.22, 2.58), c(14, 2.58, 2.80, 2.57, 2.76), c(15, 2.76, 2.92, 2.70, 2.88)]
    return pre + run, (2.44, 2.56)


def pullback_case():
    """High in the last 24h, a >10% pullback down into the zone, then a close back above it."""
    base = [c(i, 2.0 + 0.02 * i, 2.05 + 0.02 * i, 1.98 + 0.02 * i, 2.02 + 0.02 * i) for i in range(10)]
    move = [c(10, 2.20, 2.95, 2.18, 2.90), c(11, 2.90, 2.92, 2.70, 2.72), c(12, 2.72, 2.74, 2.50, 2.52),
            c(13, 2.52, 2.60, 2.46, 2.58), c(14, 2.58, 2.68, 2.55, 2.66), c(15, 2.66, 2.70, 2.60, 2.62)]
    return base + move, (2.44, 2.56)






def test_real_pullback_still_fires():
    cs, zone = pullback_case()
    v = SB.classify(cs, zone, cs[-1][0], rsi4h=55, vol1h=50_000, liq=400_000)
    assert v.kind == 'bounce' and v.action is None and v.grade_cap is None




def test_touches_from_above_only():
    zone = (2.44, 2.56)
    from_below = [c(0, 2.0, 2.1, 1.9, 2.0), c(1, 2.0, 2.5, 2.0, 2.4), c(2, 2.4, 2.6, 2.3, 2.3)]
    from_above = [c(0, 3.0, 3.1, 2.9, 3.0), c(1, 3.0, 3.0, 2.5, 2.7), c(2, 2.7, 2.8, 2.45, 2.75)]
    assert SB.support_touches(from_below, zone) == (0, 2)
    assert SB.support_touches(from_above, zone) == (2, 0)


def test_never_raises():
    assert SB.classify(None, (1, 2), 0).kind == 'none'
    assert SB.review_card('x', None) == 'x'
