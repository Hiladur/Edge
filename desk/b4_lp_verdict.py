"""Bundle #4A item 1a + 1b: one LP verdict per token, and the owner's flag-clearing rule.

lp_verdict(pools, chain, launchpad) -> {'state', 'unlocked_pct_weighted', 'main_pool', 'proof_text', 'line', ...}
  * the main pool is the highest-liquidity pool;
  * the unlocked % is LIQUIDITY-WEIGHTED across pools; a DLMM / concentrated-liquidity pool has no LP token to lock, so it is
    reported as "no LP token" and counted as unverifiable, never as "0% locked";
  * ONE LP line per card. The rug-risk wording ("LP 85% unlocked — rug risk, size small") only when the weighted unlocked % is
    >= 50 (the same approved threshold as alert_context.LPMINT_UNLOCK_PCT).
clear_allowed(...) / soft_signal_review(...): an LP-unlocked / partial flag clears ONLY on (a) a burn proof, (b) a lock proof
from a named locker, or (c) a launchpad that burns/locks LP by design (LP_BY_DESIGN), and never while mcap has fallen below
SS_MIN_MCAP_KEEP of the mcap at the flag. "Many wallets sold OK", "LP added", "holders growing", "smart wallets in" and
"attention" never clear an LP flag.
Flags: LP_VERDICT_ONE_LINE (FIX, default 1), LP_CLEAR_PROOF_SHADOW 1 / LP_CLEAR_PROOF_LIVE 0. Never raises.
"""
from __future__ import annotations

import re

import b4_common as C

# Launchpads that burn/lock LP by design. Add others ONLY with a source line.
LP_BY_DESIGN = {
    # pump.fun graduation migrates to PumpSwap (pump_fun_amm) and burns the LP tokens (pump.fun docs / RugCheck shows 100% burned)
    "pump_fun_amm": "pump.fun migration burns LP",
}
LP_BY_DESIGN_SHORT = {"pump_fun_amm": "pump.fun"}
# Pool types that have no fungible LP token (positions / bins): a lock % cannot exist for them.
NO_LP_TOKEN = re.compile(r'dlmm|clmm|whirlpool|concentrated|single[_ -]?sided|uniswap[_ -]?v[34]|univ[34]|\bv3\b|\bv4\b', re.I)
NAMED_LOCKERS = ('UNCX', 'Team Finance', 'Streamflow', 'PinkLock', 'Unicrypt', 'Mudra', 'GoPlus Locker')
UNLOCK_RUG_PCT = 50.0          # same approved threshold as alert_context.LPMINT_UNLOCK_PCT (do not change here)
LOCKED_OK_PCT = 80.0           # same as early_scan: a pool >= 80% locked counts as locked
SS_MIN_MCAP_KEEP = 0.5         # guess, shadow-test: no "Flag cleared" when mcap now < 50% of mcap at the flag
LP_SIGNALS_NEVER_CLEAR = {1: 'many wallets sold OK', 3: 'LP added', 4: 'smart wallets in', 5: 'holders growing',
                          8: 'attention in our logs'}
CHAIN_SHORT = {'solana': 'SOL', 'ethereum': 'ETH', 'base': 'BASE', 'bsc': 'BSC', 'robinhood': 'RH', 'ink': 'INK',
               'monad': 'MONAD', 'elysium': 'ELY', 'arc': 'ARC'}

_PRETTY = (
    (re.compile(r'pump_?fun_?amm|pumpswap', re.I), 'pump.fun'),
    (re.compile(r'meteora.?dlmm', re.I), 'Meteora DLMM'),
    (re.compile(r'meteora.?damm.?v2', re.I), 'Meteora DAMM v2'),
    (re.compile(r'meteora', re.I), 'Meteora'),
    (re.compile(r'raydium.?clmm', re.I), 'Raydium CLMM'),
    (re.compile(r'raydium', re.I), 'Raydium'),
    (re.compile(r'orca|whirlpool', re.I), 'Orca'),
    (re.compile(r'uniswap.?v4|univ4', re.I), 'Uniswap v4'),
    (re.compile(r'uniswap.?v3|univ3', re.I), 'Uniswap v3'),
    (re.compile(r'uniswap', re.I), 'Uniswap'),
)


def pretty_dex(dex):
    d = str(dex or '')
    for rx, name in _PRETTY:
        if rx.search(d):
            return name
    return d or 'pool'


def _family(names):
    """'Meteora' when every name starts with Meteora, else the names joined."""
    names = [n for n in dict.fromkeys(names) if n]
    if names and all(n.startswith('Meteora') for n in names):
        return 'Meteora'
    return ', '.join(names)


def _num(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _design_key(dex, launchpad=None):
    for k in (str(dex or '').lower(), str(launchpad or '').lower()):
        if k in LP_BY_DESIGN:
            return k
    return None


def classify_pool(p, launchpad=None):
    """-> one of 'design' | 'burn' | 'lock' | 'locked' | 'nolp' | 'unknown' | 'unlocked' plus locked pct."""
    dex = p.get('dex')
    pct = _num(p.get('locked_pct'))
    proof = p.get('proof')
    if _design_key(dex) or proof == 'design':
        return 'design', 100.0
    if proof == 'burn':
        return 'burn', pct if pct is not None else 100.0
    if proof == 'lock' and p.get('locker'):
        return 'lock', pct if pct is not None else 100.0
    if NO_LP_TOKEN.search(str(dex or '')) and not pct:
        return 'nolp', None
    if pct is None:
        return 'unknown', None
    if pct >= LOCKED_OK_PCT:
        return 'locked', pct
    return 'unlocked', pct


def proof_text_for(p, kind):
    if kind == 'design':
        k = _design_key(p.get('dex'))
        return 'LP burned (%s, by design)' % ((LP_BY_DESIGN_SHORT.get(k) or pretty_dex(p.get('dex'))) + ' migration')
    if kind == 'lock':
        pct = _num(p.get('locked_pct'))
        dur = (' %s' % p['lock_months'] + ' mo') if p.get('lock_months') else ''
        return 'LP %s%% locked (%s%s)' % (('%.0f' % pct) if pct is not None else '100', p.get('locker'), ',' + dur if dur else '')
    if kind == 'burn':
        return 'LP burned (on-chain proof)'
    return None


def lp_verdict(pools, chain=None, launchpad=None):
    """See module doc. pools: [{'dex', 'liq_usd', 'locked_pct', 'proof', 'locker'}]. Never raises."""
    out = {'state': 'unknown', 'unlocked_pct_weighted': None, 'unverifiable_pct': None, 'main_pool': None,
           'proof_text': None, 'line': None, 'pools': []}
    try:
        ps = [dict(p) for p in (pools or []) if isinstance(p, dict)]
        if not ps:
            return out
        for p in ps:
            p['kind'], p['pct'] = classify_pool(p, launchpad)
            p['liq'] = max(0.0, _num(p.get('liq_usd')) or 0.0)
        total = sum(p['liq'] for p in ps)
        for p in ps:
            p['w'] = (p['liq'] / total) if total > 0 else 1.0 / len(ps)
        ps.sort(key=lambda p: -p['liq'])
        main = ps[0]
        out['main_pool'] = {k: main.get(k) for k in ('dex', 'liq_usd', 'locked_pct', 'proof', 'locker', 'kind')}
        out['pools'] = [{k: p.get(k) for k in ('dex', 'liq_usd', 'locked_pct', 'kind', 'w')} for p in ps]
        safe = ('design', 'burn', 'lock', 'locked')
        unl = sum(p['w'] * (100.0 - p['pct']) / 100.0 for p in ps if p['kind'] in ('unlocked', 'locked') and p['pct'] is not None)
        unv = sum(p['w'] for p in ps if p['kind'] in ('nolp', 'unknown'))
        verifiable = [p for p in ps if p['kind'] not in ('nolp', 'unknown')]
        out['unlocked_pct_weighted'] = round(unl * 100.0, 1) if verifiable else None
        out['unverifiable_pct'] = round(unv * 100.0, 1)
        out['proof_text'] = proof_text_for(main, main['kind'])
        other = [p for p in ps[1:] if p['kind'] not in safe or (p['pct'] is not None and p['pct'] < 100 and p['kind'] == 'locked')]
        other_pct = round(sum(p['w'] for p in ps[1:] if p['kind'] not in ('design', 'burn', 'lock')
                              and not (p['kind'] == 'locked' and (p['pct'] or 0) >= 99.5)) * 100.0)
        if not verifiable:
            out['state'] = 'unverifiable'
            names = _family(pretty_dex(p.get('dex')) for p in ps)
            nolp = any(p['kind'] == 'nolp' for p in ps)
            out['line'] = '⚠️ LP lock unverifiable (%s%s)' % (names, ': no LP token' if nolp else '')
            return out
        wu = out['unlocked_pct_weighted']
        if wu >= UNLOCK_RUG_PCT:
            out['state'] = 'unlocked'
            out['line'] = '⚠️ LP %s%% unlocked — rug risk, size small' % ('%.0f' % wu)
            return out
        main_safe = main['kind'] in safe
        if main_safe and other and other_pct >= 1:
            out['state'] = 'partial'
            k = main['kind']
            if k == 'design':
                mk = _design_key(main.get('dex'))
                head = 'main pool burned (%s, by design)' % (LP_BY_DESIGN_SHORT.get(mk) or pretty_dex(main.get('dex')))
            elif k == 'lock':
                head = 'main pool locked (%s)' % main.get('locker')
            elif k == 'burn':
                head = 'main pool burned'
            else:
                head = 'main pool %s%% locked' % ('%.0f' % (main['pct'] or 0))
            fam = _family(pretty_dex(p.get('dex')) for p in other)
            out['line'] = '⚠️ LP: %s · %d%% of liquidity in unlockable %s pool%s' % (
                head, other_pct, fam, '' if len(other) == 1 else 's')
            return out
        if not main_safe and wu >= 1:
            out['state'] = 'partial'
            out['line'] = '⚠️ LP %s%% unlocked (liquidity-weighted across %d pool%s)' % (
                '%.0f' % wu, len(ps), '' if len(ps) == 1 else 's')
            return out
        out['state'] = {'design': 'design', 'burn': 'burned', 'lock': 'locked', 'locked': 'locked'}.get(main['kind'], 'locked')
        out['line'] = None        # nothing to warn about; the card keeps its normal locked/burned wording
        return out
    except Exception:
        return out


def flag_text(verdict):
    """The verdict line without the leading ⚠️ (risk_flags are joined into one ⚠️ line by the card builder)."""
    ln = (verdict or {}).get('line')
    return re.sub(r'^⚠️\s*', '', ln) if ln else None


def rug_locked_pct(verdict):
    """lp_locked_or_burned value that makes the existing rug line see the WEIGHTED unlocked share. None = leave as is."""
    wu = (verdict or {}).get('unlocked_pct_weighted')
    if wu is None:
        return None
    return round(100.0 - wu, 1)


def pools_from_rugcheck(data):
    """RugCheck report -> pools for lp_verdict. Liquidity per market = lp.baseUSD + lp.quoteUSD. Locker names only when the
    report names one (data['lockers'][*]['type'/'name']); otherwise proof stays None. Never raises."""
    out = []
    try:
        lockers = []
        for v in (data.get('lockers') or {}).values() if isinstance(data.get('lockers'), dict) else []:
            nm = str((v or {}).get('type') or (v or {}).get('name') or '')
            for known in NAMED_LOCKERS:
                if known.lower().replace(' ', '') in nm.lower().replace(' ', ''):
                    lockers.append(known)
        for m in data.get('markets') or []:
            lp = m.get('lp') if isinstance(m.get('lp'), dict) else {}
            pct = lp.get('lpLockedPct')
            if pct is None:
                pct = lp.get('lockedPct') if lp.get('lockedPct') is not None else m.get('lpLockedPct')
            pct = _num(pct)
            b, q = _num(lp.get('baseUSD')), _num(lp.get('quoteUSD'))
            liq = (b or 0) + (q or 0) if (b is not None or q is not None) else _num(m.get('liquidityUSD'))
            dex = m.get('marketType') or m.get('pubkey') or 'market'
            p = {'dex': dex, 'liq_usd': liq, 'locked_pct': pct, 'proof': None, 'locker': None}
            if _design_key(dex):
                p['proof'] = 'design'
            elif pct is not None and pct >= LOCKED_OK_PCT and lockers:
                p['proof'], p['locker'] = 'lock', lockers[0]
            out.append(p)
        vals = [p['locked_pct'] for p in out if p['locked_pct'] is not None]
        if vals and max(vals) <= 1.0:                       # RugCheck sometimes reports 0-1 fractions
            for p in out:
                if p['locked_pct'] is not None:
                    p['locked_pct'] *= 100.0
    except Exception:
        return out
    return out


# ------------------------------------------------------------------ 1a: soft-signal flag clearing
def proof_from_row(tok, cur=None):
    """(kind, text) of a clear-proof from data already on the row: an LP event naming a locker / a burn, or a by-design dex.
    Accepted shapes: tok['lp_event'] = {'type': 'lock'|'burn', 'locker': 'UNCX', 'months': 12}; tok/ds 'dex' / 'dexId'."""
    try:
        ev = tok.get('lp_event') or (cur or {}).get('lp_event') or {}
        if isinstance(ev, dict) and ev.get('type') == 'lock' and ev.get('locker'):
            mo = (', %s mo' % ev['months']) if ev.get('months') else ''
            return 'lock', 'LP %s%% locked (%s%s)' % (('%.0f' % ev['pct']) if ev.get('pct') else '100', ev['locker'], mo)
        if isinstance(ev, dict) and ev.get('type') == 'burn':
            return 'burn', 'LP burned (on-chain proof)'
        ds = (cur or {}).get('ds') or {}
        for dex in (tok.get('dex'), tok.get('launchpad'), ds.get('dex'), ds.get('dexId')):
            k = _design_key(dex)
            if k:
                return 'design', 'LP burned (%s migration, by design)' % LP_BY_DESIGN_SHORT.get(k, k)
    except Exception:
        pass
    return None, None


def is_lp_flag(flags):
    return any(re.search(r'unlock', str(f), re.I) for f in (flags or []))


def clear_allowed(tok, sigs, old_send, mcap_now=None, flag_mcap=None, cur=None):
    """-> (would_send, reason, proof_text). The owner's rule; see module doc."""
    mn, mf = _num(mcap_now), _num(flag_mcap)
    if mn is not None and mf and mf > 0 and mn < SS_MIN_MCAP_KEEP * mf:
        return False, 'mcap %s since flag (< %d%% kept)' % (C.fmt_pct((mn / mf - 1) * 100, True), SS_MIN_MCAP_KEEP * 100), None
    if is_lp_flag(tok.get('flags')):
        kind, txt = proof_from_row(tok, cur)
        if not kind:
            return False, 'no lock/burn proof', None
        others = [f for f in (tok.get('flags') or []) if not re.search(r'unlock', str(f), re.I)]
        if others and not old_send:
            return False, 'LP proof found but other flags not cleared', txt
        return True, 'LP %s proof' % kind, txt
    return bool(old_send), ('old rule' if old_send else 'no clearing signal'), None


def card_text(tok, grade, up, proof_txt, sigs):
    tick = tok.get('ticker')
    tick = ('$' + str(tick).lstrip('$')) if tick else '?'
    ch = CHAIN_SHORT.get(str(tok.get('chain') or '').lower(), str(tok.get('chain') or '?').upper())
    names = {2: 'authority revoked/renounced', 6: 'tax dropped', 7: 'known false-positive pattern'}
    tail = proof_txt or ' · '.join(names[x] for x in sigs if x in names) or 'signals ' + ','.join(map(str, sigs))
    return '⬆️ Flag cleared · %s (%s) · %s→%s · %s' % (tick, ch, grade, up, tail)


def soft_signal_review(tok, sigs, cur, old_send, old_up, old_card, key=None, now=None):
    """Called from soft_signal_shadow.tick. Logs old vs new (shadow) and returns the new decision dict:
    {'would_send', 'would_grade', 'would_card', 'reason', 'live'}; live=True means the caller should use it."""
    live, shadow = C.mode('LP_CLEAR_PROOF')
    g = tok.get('grade') or 'C'
    mcap_now = ((cur or {}).get('ds') or {}).get('mcap')
    send, reason, proof = clear_allowed(tok, sigs, old_send, mcap_now, tok.get('mcap'), cur)
    up = old_up if send else g
    if send and up == g:
        grades = 'FDCBA'
        up = grades[min(grades.index(g) + 1, 4)] if g in grades else g
    card = card_text(tok, g, up, proof, sigs) if send else None
    res = {'would_send': send, 'would_grade': up, 'would_card': card, 'reason': reason, 'live': bool(live)}
    if shadow or live:
        C.shadow_log('lp_clear_proof', 'LP_CLEAR_PROOF_%s' % ('LIVE' if live else 'SHADOW'), source=tok.get('source'),
                     chain=tok.get('chain'), ca=tok.get('ca'), ticker=tok.get('ticker'),
                     before={'would_send': old_send, 'would_card': old_card},
                     after={'would_send': send, 'would_card': card}, reason=reason, signals=list(sigs or []),
                     flags=tok.get('flags'), flag_mcap=tok.get('mcap'), mcap_now=mcap_now, key=key, ts=now)
    return res


# ------------------------------------------------------------------ 1b: early_scan hooks
def attach(out, data):
    """parse_rugcheck_safety hook: add out['lp_pools'] + out['lp_verdict'] (additive keys only)."""
    if not C.flag('LP_VERDICT_ONE_LINE'):
        return out
    pools = pools_from_rugcheck(data)
    if pools:
        out['lp_pools'] = pools
        out['lp_verdict'] = lp_verdict(pools, 'solana')
    return out


def risk_flag(row):
    """safety_decision hook: the ONE LP flag text from the verdict, or None (caller keeps its old wording)."""
    if not C.flag('LP_VERDICT_ONE_LINE'):
        return None
    v = row.get('lp_verdict')
    if not isinstance(v, dict) or v.get('state') in (None, 'unknown'):
        return None
    if v.get('state') in ('design', 'burned', 'locked'):
        return None
    return flag_text(v)


def fix_alert_inputs(row, live, warns):
    """format_alert hook: drop the raw 'LP notes: …' dump when the verdict already says it, and give the rug line the
    liquidity-weighted locked %. Returns (live, warns). Logs every changed card (48 h review)."""
    if not C.flag('LP_VERDICT_ONE_LINE'):
        return live, warns
    v = row.get('lp_verdict')
    if not isinstance(v, dict) or v.get('state') in (None, 'unknown'):
        return live, warns
    before = list(warns)
    warns = [w for w in warns if not str(w).startswith('LP notes:')]
    lk = rug_locked_pct(v)
    old_lp = live.get('lp_locked_or_burned')
    if lk is not None:
        live = dict(live)
        live['lp_locked_or_burned'] = lk
    if warns != before or old_lp != live.get('lp_locked_or_burned'):
        C.shadow_log('lp_verdict', 'LP_VERDICT_ONE_LINE', source=row.get('source') or 'early', chain=row.get('chain'),
                     ca=row.get('contract') or row.get('address'), ticker=row.get('symbol') or row.get('ticker'),
                     before={'warns': before, 'lp_locked_or_burned': old_lp},
                     after={'warns': warns, 'lp_locked_or_burned': live.get('lp_locked_or_burned')},
                     reason='one LP verdict line (%s)' % v.get('state'), lp_notes=row.get('lp_notes'), pools=v.get('pools'))
    return live, warns


# ------------------------------------------------------------------ 1b: send-time cleaner (any card already in the outbox)
_RUG = re.compile(r'^(>\s*)?⚠️ LP (?:\d+(?:\.\d+)?% )?unlocked(?: \+ mintable supply)? — rug risk')
_LP_SEG = re.compile(r'^(?:LP (?:partially )?unlocked(?: \(\d+(?:\.\d+)?%\))?|LP \d+(?:\.\d+)?% unlocked|LP notes: .*)$', re.I)


def one_line(text):
    """Within each block: when a ⚠️ rug line already names the LP, drop the duplicate LP segments (LP unlocked (100%),
    LP partially unlocked, LP notes: …) from the other ⚠️ lines. A line left empty is removed. Wording only."""
    lines = text.split('\n')
    drop = set()
    for s, e in C.token_blocks(text):
        rug = [i for i in range(s, e) if _RUG.match(lines[i])]
        if not rug:
            continue
        for i in range(s, e):
            if i in rug:
                continue
            raw = lines[i]
            pre = re.match(r'^(>\s*)?', raw).group(0)
            body = raw[len(pre):]
            if not body.startswith('⚠️'):
                continue
            segs = [x.strip() for x in body[2:].strip().split(' · ')]
            keep = [x for x in segs if not _LP_SEG.match(x)]
            if len(keep) == len(segs):
                continue
            if keep:
                lines[i] = pre + '⚠️ ' + ' · '.join(keep)
            else:
                drop.add(i)
    if not drop and '\n'.join(lines) == text:
        return text
    return '\n'.join(ln for i, ln in enumerate(lines) if i not in drop)
