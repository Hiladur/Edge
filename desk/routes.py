"""Forum-topic routing for swagbot (ROUTING_V2, default OFF).

When the flag is off, enqueue still records a `route` key on each outbox row,
but sender.py keeps the existing main-chat / C-log behaviour. Destination
chat ids and topic thread ids live in routing.json — never in this module
as live send targets until topics_setup.py fills them in.

8 Dec 2026 layout (routing-only; no grade/threshold changes)
-----------------------------------------------------------
classify_route returns the single PRIMARY topic:

  🛠 Utility        – single-token cards tagged 🧩 Utility (not ❔ Unclear / 🐸 Meme)
  🆕 New launches   – every other fresh/early card (any A/B/C)
  🅰️🅱️ A/B alerts  – every other A/B card (pump, vol, dip, floor, szone, …)
  📋 C alerts       – every other C card (including szone C); key remains 'clog'
  smart_money / narrative / risk / reports / followups – unchanged
  D/F stay silent

DM-worthy cards are also sent to the private DM ('main') and the ⭐ Top plays
topic, and they stay in their primary topic (Utility or A/B alerts).
Meme launches never go to the DM or Top plays; only utility-tagged A/B
fresh/early cards are DM-worthy among launches.

8 Dec 2026 15:01 IST launch split (user approved; routing-only)
--------------------------------------------------------------
  🆕 Utility launches – fresh/early launch cards tagged 🧩 Utility (any A/B/C).
                        They no longer also go to 🛠 Utility (no duplicate).
  🆕 Meme launches    – fresh/early launch cards tagged 🐸 Meme or ❔ Unclear
                        (topic 51, renamed from 🆕 New launches; key 'new_launches').
  🛠 Utility          – non-launch utility-tagged cards only.
DM rule for utility A/B launches and the ⭐ Top plays copy are unchanged.

Sender compatibility: the live sender (pid 8940) must not be restarted and only
resolves route keys that were in TOPIC_KEYS when it started. It re-reads
routing.json on every row, though. So the new topic is reached through the
retired 'setups' key (old 🔁 Setups topic, thread 3, no rows ever routed to it):
classify_route returns 'setups' for utility launches and routing.json
topics.setups.thread_id = 419 (🆕 Utility launches). The descriptive key
'utility_launches' (thread 419) is kept for new code / after a sender restart.

Multi-destination approach
--------------------------
destinations() returns [primary, ...] extras. Enqueue inserts one outbox row
per destination after a single registry / dedupe / follow-up pass on the
primary card. Copy rows use a unique key suffix (':main', ':top_plays') so
they do not collide with exact-dedupe, do not re-run registry_pass, and do
not double-count follow-ups. The sender still delivers one row to one
chat/thread; retries are per destination.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(os.environ.get('DESK_DATA', './data'))
ROUTING_FILE = ROOT / 'routing.json'
CLOG_FILE = ROOT / 'clog.json'
CHAT_FILE = ROOT / 'alert_chat_id.txt'

# Private DM stays the high-conviction inbox.
DEFAULT_MAIN_CHAT = os.environ.get('TG_DM_CHAT_ID', '')
# Legacy C-log group, replaced by the 📋 C alerts topic once ROUTING_V2 is on.
LEGACY_CLOG_CHAT = os.environ.get('TG_LEGACY_CLOG_CHAT_ID', '')

# Old momentum/setups keys stay so in-flight rows and leftover topics still resolve.
# New cards are not classified into momentum or setups.
TOPIC_KEYS = (
    'momentum',
    'setups',
    'smart_money',
    'narrative',
    'risk',
    'clog',
    'reports',
    'followups',
    'utility',
    'new_launches',
    'ab_alerts',
    'top_plays',
    'utility_launches',
)

TOPIC_TITLES = {
    'momentum': '🚀 Momentum',
    'setups': '🔁 Setups',
    'smart_money': '👛 Smart money',
    'narrative': '🧠 Narrative',
    'risk': '🛑 Risk',
    'clog': '📋 C alerts',
    'reports': '📊 Reports',
    'followups': '📈 Follow-ups',
    'utility': '🛠 Utility',
    'new_launches': '🆕 Meme launches',
    'ab_alerts': '🅰️🅱️ A/B alerts',
    'top_plays': '⭐ Top plays',
    'utility_launches': '🆕 Utility launches',
}

# 8 Dec 2026 launch split: route key written to the outbox for utility-tagged
# fresh/early launches. 'setups' is a retired key the running sender already
# knows; routing.json points it at the 🆕 Utility launches thread (419).
# Switch to 'utility_launches' once the sender has been restarted with this file.
UTILITY_LAUNCHES_ROUTE = 'setups'

# Specialized sources keep their own topics (C grades still go to C alerts).
SPECIAL_SOURCE_TOPIC = {
    'cielo': 'smart_money',
    'netflow': 'smart_money',
    'thesis': 'narrative',
    'ideas': 'narrative',
    'xlists': 'narrative',
    'xlist': 'narrative',
    'lists': 'narrative',
    'mcg': 'narrative',          # bundle #3 item 1: MCG Live guest cards from the server script (ungraded)
    'ca_warn': 'risk',
    'ca_verify': 'risk',
    'rug': 'risk',
    'ruguard': 'risk',
    'ghwatch': 'reports',
    'system': 'reports',
    'report': 'reports',
    'reports': 'reports',
    'usage': 'reports',
    'export': 'reports',
}

# General scanners: launches vs the shared A/B topic. Utility is checked first.
GENERAL_SOURCE_TOPIC = {
    'fresh': 'new_launches',
    'early': 'new_launches',
    'pump': 'ab_alerts',
    'vol': 'ab_alerts',
    'szone': 'ab_alerts',
    'dip': 'ab_alerts',
    'floor': 'ab_alerts',
    'lpmint': 'ab_alerts',
}

# Union kept for callers / tests that still consult SOURCE_TOPIC.
SOURCE_TOPIC = {**GENERAL_SOURCE_TOPIC, **SPECIAL_SOURCE_TOPIC}

LAUNCH_SOURCES = frozenset({'fresh', 'early'})

MAIN_STATUSES = frozenset({'pending', 'sending', 'sent', 'uncertain'})
CLOG_STATUSES = frozenset({'pending_clog', 'sending_clog', 'sent_clog', 'uncertain_clog'})

_CONF_LINE = re.compile(r'High-confluence setup:\s*(.+)')
_LIFTED = re.compile(r'⬆️\s*Lifted to B')
_GRADE_LINE = re.compile(r'^[>\s]*(?:\*\*)?[🟢🟡🟠🔴⚪]?\s*([ABCDF])\s*·')
# Kind tag on cards is 🧩 Utility (the 🛠 Utility topic title is not the tag).
_UTILITY_TAG = re.compile(r'🧩\s*Utility\b')


def default_routing():
    return {
        '_note': (
            'Forum-topic routing for @swagalertsbot. routing_v2 stays false until '
            'topics_setup.py has written group_chat_id and all topic thread ids. '
            'When off, cards still go to the private DM (A/B/ungraded) and the '
            'legacy C-log group. D/F stay silent. Liq floor is unchanged. '
            '8 Dec layout: utility, new_launches, ab_alerts, clog (C alerts), '
            'top_plays + DM fan-out. Momentum and Setups stay in the map but '
            'receive no new cards.'
        ),
        'routing_v2': False,
        'topics_v3': False,
        'main_chat_id': DEFAULT_MAIN_CHAT,
        'group_chat_id': None,
        'legacy_clog_chat_id': LEGACY_CLOG_CHAT,
        'topics': {k: {'title': TOPIC_TITLES[k], 'thread_id': None} for k in TOPIC_KEYS},
    }


def load_routing(path=None):
    path = Path(path) if path else ROUTING_FILE
    cfg = default_routing()
    try:
        raw = json.loads(path.read_text())
    except Exception:
        return cfg
    if not isinstance(raw, dict):
        return cfg
    for k in ('routing_v2', 'topics_v3', 'main_chat_id', 'group_chat_id', 'legacy_clog_chat_id', '_note'):
        if k in raw:
            cfg[k] = raw[k]
    topics = raw.get('topics') or {}
    if isinstance(topics, dict):
        for key in TOPIC_KEYS:
            src = topics.get(key) or {}
            if isinstance(src, dict):
                if src.get('title'):
                    cfg['topics'][key]['title'] = src['title']
                if 'thread_id' in src:
                    cfg['topics'][key]['thread_id'] = src['thread_id']
        # 9 Dec 2026: keep non-route topic keys (e.g. "shadow" = the Shadow runs topic, thread 1198) so a
        # load/save round trip through topics_setup.py does not drop them. They are not in TOPIC_KEYS,
        # so routing_ready and card routing are unaffected.
        for key, src in topics.items():
            if key not in TOPIC_KEYS and isinstance(src, dict) and key not in cfg['topics']:
                cfg['topics'][key] = dict(src)
    return cfg


def save_routing(cfg, path=None):
    path = Path(path) if path else ROUTING_FILE
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + '\n')
    tmp.replace(path)
    return path


def routing_v2_enabled(cfg=None):
    env = os.environ.get('ROUTING_V2', '').strip().lower()
    if env in ('1', 'true', 'on', 'yes'):
        return True
    if env in ('0', 'false', 'off', 'no'):
        return False
    if cfg is None:
        cfg = load_routing()
    return bool(cfg.get('routing_v2'))


def _chat_ok(chat):
    return bool(re.fullmatch(r'-?\d+', str(chat or '').strip()))


def main_chat_id(cfg=None):
    cfg = cfg or load_routing()
    chat = str(cfg.get('main_chat_id') or '').strip()
    if _chat_ok(chat):
        return chat
    try:
        chat = CHAT_FILE.read_text().strip()
    except OSError:
        chat = DEFAULT_MAIN_CHAT
    return chat if _chat_ok(chat) else DEFAULT_MAIN_CHAT


def legacy_clog_chat_id(cfg=None):
    cfg = cfg or load_routing()
    chat = str(cfg.get('legacy_clog_chat_id') or '').strip()
    if _chat_ok(chat):
        return chat
    try:
        raw = json.loads(CLOG_FILE.read_text())
        chat = str(raw.get('chat_id') or '').strip()
        if _chat_ok(chat):
            return chat
    except Exception:
        pass
    return LEGACY_CLOG_CHAT


def routing_ready(cfg=None):
    """True when the group and all topic thread ids (including new layout keys) are filled in."""
    cfg = cfg or load_routing()
    if not _chat_ok(cfg.get('group_chat_id')):
        return False
    topics = cfg.get('topics') or {}
    for key in TOPIC_KEYS:
        tid = (topics.get(key) or {}).get('thread_id')
        if tid is None or tid == '':
            return False
        try:
            int(tid)
        except (TypeError, ValueError):
            return False
    return True


def letter_grade(text):
    """Local copy so routes.py can be imported without loading relay_lib side effects."""
    for ln in (text or '').split('\n')[:25]:
        s = ln.strip()
        if s.startswith('Grades:'):
            continue
        m = _GRADE_LINE.match(s)
        if m:
            return m.group(1)
    return None


def grade_line_count(text):
    n = 0
    for ln in (text or '').split('\n'):
        s = ln.strip()
        if s.startswith('Grades:'):
            continue
        if _GRADE_LINE.match(s):
            n += 1
    return n


def is_utility_tagged(text):
    """True only for a single-token card carrying the 🧩 Utility kind tag.

    ❔ Unclear and 🐸 Meme do not count. 🛠 Code / GitHub lines are ignored.
    Digests (more than one grade line) never count as utility.
    """
    if grade_line_count(text) > 1:
        return False
    for ln in (text or '').split('\n'):
        s = ln.strip()
        if s.startswith('> '):
            s = s[2:].strip()
        s = s.strip('*').strip()
        if s.startswith('🛠'):
            continue
        if _UTILITY_TAG.search(s):
            return True
    return False


def confluence_signal_count(text):
    """Count CTR-43 high-confluence bits ('volume rising + bouncing off support + N Cielo wallets')."""
    for ln in (text or '').split('\n'):
        m = _CONF_LINE.search(ln)
        if not m:
            continue
        body = m.group(1).strip().strip('*').strip()
        if not body:
            return 0
        return len([p.strip() for p in body.split('+') if p.strip()])
    return 0


def is_lifted_to_b(text, source=None):
    if (source or '').lower() == 'lpmint':
        return True
    return bool(_LIFTED.search(text or ''))


def is_dm_worthy(source, text, grade=None):
    """Cards that also go to the private DM and the ⭐ Top plays topic."""
    source = (source or '').strip().lower()
    if grade is None:
        grade = letter_grade(text)
    if source == 'followup' or grade in ('D', 'F'):
        return False
    # Fresh/early: only utility-tagged A/B. Meme launches never ping DM or Top plays.
    if source in LAUNCH_SOURCES:
        return bool(is_utility_tagged(text) and grade in ('A', 'B'))
    if grade == 'A' or is_lifted_to_b(text, source):
        return True
    if grade == 'B' and confluence_signal_count(text) >= 3:
        return True
    return False


def _text_topic_hint(text):
    first = (text or '').lstrip()
    head = first.split('\n', 1)[0]
    if head.startswith('🛑') or head.startswith('✅ CA') or 'CA warning' in head or 'CA now confirmed' in head:
        return 'risk'
    if '🧠 Thesis' in head or head.startswith('🔭 X lists') or 'X lists' in head[:40]:
        return 'narrative'
    if 'Smart money net flow' in first[:200] or head.startswith('👛 Smart money'):
        return 'smart_money'
    if '🧪 Test' in head or 'Support-zone' in head:
        return 'ab_alerts'
    if head.startswith('🚀 Follow-up'):
        return None
    return None


def classify_route(source, text, grade=None):
    """Return the primary route key: a topic key, or None (silent: D/F).

    'main' is no longer a primary route; DM is a fan-out extra (see destinations).
    Liquidity-floor suppression is applied in enqueue before this is stored.
    """
    source = (source or '').strip().lower()
    if grade is None:
        grade = letter_grade(text)

    if source == 'followup':
        return 'followups'  # user 7 Dec: all follow-ups in their own topic

    if grade in ('D', 'F'):
        return None

    special = SPECIAL_SOURCE_TOPIC.get(source)
    if special:
        if grade == 'C':
            return 'clog'
        return special

    # 8 Dec 2026 launch split: utility-tagged launches go to 🆕 Utility launches only.
    if source in LAUNCH_SOURCES:
        if grade in ('A', 'B', 'C') and is_utility_tagged(text):
            return UTILITY_LAUNCHES_ROUTE
        return 'new_launches'

    if grade in ('A', 'B', 'C') and is_utility_tagged(text):
        return 'utility'

    if grade == 'C':
        return 'clog'

    if source in GENERAL_SOURCE_TOPIC:
        return GENERAL_SOURCE_TOPIC[source]

    hint = _text_topic_hint(text)
    if hint:
        return hint

    if grade in ('A', 'B'):
        return 'ab_alerts'
    # Ungraded system / digest / report-style messages.
    return 'reports'


def extra_destinations(source, text, grade=None, primary=None):
    """Fan-out routes (DM + Top plays) for a DM-worthy card, excluding the primary."""
    if primary is None:
        primary = classify_route(source, text, grade=grade)
    if not primary:
        return []
    if not is_dm_worthy(source, text, grade):
        return []
    return [d for d in ('main', 'top_plays') if d != primary]


def destinations(source, text, grade=None):
    """Primary topic first, then DM and Top plays when the card is DM-worthy."""
    primary = classify_route(source, text, grade=grade)
    if not primary:
        return []
    return [primary] + extra_destinations(source, text, grade=grade, primary=primary)


def followup_route(prev_route, status):
    """Route for a 🚀 Follow-up card: always the Follow-ups topic (user 7 Dec)."""
    return 'followups'
    if prev_route in TOPIC_KEYS or prev_route == 'main':
        return prev_route
    if status in CLOG_STATUSES or status == 'pending_clog':
        return 'clog'
    return 'main'


def _thread_id(cfg, key):
    tid = ((cfg.get('topics') or {}).get(key) or {}).get('thread_id')
    if tid is None or tid == '':
        return None
    try:
        return int(tid)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------
# 10 Dec 2026 topics v3 ("action-first" layout). SENDER-SIDE mapping only: enqueue / classify_route /
# destinations and the stored outbox.route values are unchanged (other jobs read them), so scanner loops
# running older code keep working. The sender maps each stored row to its v3 topic at send time.
#
#   🎯 Buy now (thread 53, key top_plays)  – exactly the DM-worthy cards (is_dm_worthy), posted once
#   ⏳ Waiting for trigger (52, ab_alerts) – every other non-launch A/B card incl. 🧪 Test cards
#   🚀 New launches (51, new_launches)     – A/B launch cards that are not Buy now (meme + utility)
#   🏁 Exits & updates (15, followups)     – every 🚀 follow-up + everything routed to risk
#   🐋 Wallet flow (4, smart_money) · 📰 Narrative watch (5, narrative)
#   🌍 Macro (new thread, key macro)       – the 🌐 Macro cards / risk-off banner of swag-macro
#   📊 Reports & system (8, reports)       – reports + the hourly C digest
#   C cards (incl. C launches)             – never sent singly: row is logged (status sent_clog) and listed in the digest
#   retired: utility(50) utility_launches/setups(419) clog(7) risk(6) – never resolved in v3
# Kill switch: file scanner_relay/topics_v3.disabled (or routing.json "topics_v3": false) -> old routing at once.
# ---------------------------------------------------------------------------------------------
V3_KILL_FILE = ROOT / 'topics_v3.disabled'

V3_TITLES = {
    'top_plays': '🎯 Buy now',
    'ab_alerts': '⏳ Waiting for trigger',
    'new_launches': '🚀 New launches',
    'followups': '🏁 Exits & updates',
    'smart_money': '🐋 Wallet flow',
    'narrative': '📰 Narrative watch',
    'macro': '🌍 Macro',
    'reports': '📊 Reports & system',
}
V3_RETIRED_KEYS = ('utility', 'utility_launches', 'setups', 'clog', 'risk', 'momentum')
_V3_MACRO_HEAD = re.compile(r'^(?:🌐\s*Macro\b|🔴\s*Macro risk-off\b)')


def topics_v3_enabled(cfg=None):
    """True when routing.json has topics_v3 on AND the kill-switch file is absent."""
    try:
        if V3_KILL_FILE.exists():
            return False
    except OSError:
        return False
    if cfg is None:
        cfg = load_routing()
    return bool(cfg.get('topics_v3'))


def is_macro_text(text):
    for ln in (text or '').split('\n'):
        if ln.strip():
            return bool(_V3_MACRO_HEAD.match(ln.strip()))
    return False


def _row_get(row, key):
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[key] if key in row.keys() else None
    except Exception:
        return None


def v3_classify(row):
    """Return (topic_key, skip). skip is None, 'collapsed' (card is delivered by its :top_plays/:main copies)
    or 'digest' (C card: logged, listed in the hourly C digest, never sent singly). topic_key may be 'main'."""
    status = _row_get(row, 'status') or ''
    route = _row_get(row, 'route')
    text = _row_get(row, 'text')
    source = (_row_get(row, 'source') or '').strip().lower()
    grade = _row_get(row, 'grade')
    if grade is None and text:
        grade = letter_grade(text)
    clog_status = status in CLOG_STATUSES or status == 'pending_clog'
    # bundle #2 item 6: ⏳ Waiting-for-trigger cards go to topic 52 (ab_alerts), never the C digest. Guarded, flag CATALYST_WAIT_CARDS.
    try:
        if text and str(text).startswith('⏳ '):
            import sys as _sys
            import b2_flags as _b2f
            if _b2f.flag('CATALYST_WAIT_CARDS'):
                return 'ab_alerts', None
    except Exception:
        pass

    if source == 'followup' or route == 'followups':
        return 'followups', None
    if source == 'firstseen':      # bundle #3 8c: first-seen card (posted instead of a C digest line) -> ⏳ Waiting for trigger
        return 'ab_alerts', None
    if route == 'main':
        return 'main', None
    if route == 'top_plays':
        return 'top_plays', None
    if not route and text is not None:
        route = classify_route(source, text, grade=grade)
        if route == 'main' and clog_status:
            route = 'clog'
    # A DM-worthy primary row is replaced by its :top_plays copy (Buy now) + :main copy (DM): post once.
    if text is not None and _row_get(row, '_buy_copy') and is_dm_worthy(source, text, grade):
        return None, 'collapsed'
    if clog_status or route == 'clog':
        return None, 'digest'
    if route == 'risk':
        return 'followups', None
    if route == 'reports':
        if source == 'report' and is_macro_text(text):
            return 'macro', None
        return 'reports', None
    if route in ('smart_money', 'narrative'):
        return route, None
    if route in ('new_launches', 'setups', 'utility_launches'):
        return 'new_launches', None
    if route in ('ab_alerts', 'utility', 'momentum'):
        return 'ab_alerts', None
    return route, None


def _sender_destination_v3(row, cfg):
    key, skip = v3_classify(row)
    if skip:
        return {'chat_id': None, 'thread_id': None, 'mode': skip, 'error': 'v3_skip_' + skip, 'skip': skip}
    if key is None:
        return {'chat_id': None, 'thread_id': None, 'mode': None, 'error': 'no_route'}
    if key == 'main':
        return {'chat_id': main_chat_id(cfg), 'thread_id': None, 'mode': 'main', 'error': None}
    if key not in TOPIC_KEYS and key != 'macro':
        return {'chat_id': None, 'thread_id': None, 'mode': key, 'error': 'unknown_route'}
    group = str(cfg.get('group_chat_id') or '').strip()
    tid = _thread_id(cfg, key)
    if not _chat_ok(group) or tid is None:
        return {'chat_id': None, 'thread_id': None, 'mode': key, 'error': 'routing_incomplete'}
    return {'chat_id': group, 'thread_id': tid, 'mode': key, 'error': None}



def sender_destination(row, cfg=None, v2=None):
    """Map an outbox row to (chat_id, thread_id, mode, error).

    chat_id None means 'use the default CHAT_FILE main chat'.
    mode is 'main', 'clog', or a topic key.
    When v2 is off, status alone decides (legacy behaviour).
    When v2 is on and the destination is incomplete, error is set and
    the sender must leave the row pending — never fall back to the DM.
    """
    cfg = cfg or load_routing()
    if v2 is None:
        v2 = routing_v2_enabled(cfg)
    status = ''
    route = None
    if isinstance(row, dict):
        status = row.get('status') or ''
        route = row.get('route')
        text = row.get('text')
        source = row.get('source')
        grade = row.get('grade')
    else:
        # sqlite3.Row
        keys = row.keys()
        status = row['status'] if 'status' in keys else ''
        route = row['route'] if 'route' in keys else None
        text = row['text'] if 'text' in keys else None
        source = row['source'] if 'source' in keys else None
        grade = row['grade'] if 'grade' in keys else None

    if not v2:
        if status in CLOG_STATUSES or status == 'pending_clog':
            clog = legacy_clog_chat_id(cfg)
            return {'chat_id': clog, 'thread_id': None, 'mode': 'clog', 'error': None}
        return {'chat_id': None, 'thread_id': None, 'mode': 'main', 'error': None}

    if topics_v3_enabled(cfg):
        return _sender_destination_v3(row, cfg)

    if not route:
        route = classify_route(source, text, grade=grade)
        # Rows enqueued without a stored route: a C-log status never goes to the DM.
        if route == 'main' and (status in CLOG_STATUSES or status == 'pending_clog'):
            route = 'clog'

    if not route:
        return {'chat_id': None, 'thread_id': None, 'mode': None, 'error': 'no_route'}

    if route == 'main':
        return {'chat_id': main_chat_id(cfg), 'thread_id': None, 'mode': 'main', 'error': None}

    if route not in TOPIC_KEYS:
        return {'chat_id': None, 'thread_id': None, 'mode': route, 'error': 'unknown_route'}

    group = str(cfg.get('group_chat_id') or '').strip()
    tid = _thread_id(cfg, route)
    if not _chat_ok(group) or tid is None:
        return {'chat_id': None, 'thread_id': None, 'mode': route, 'error': 'routing_incomplete'}
    return {'chat_id': group, 'thread_id': tid, 'mode': route, 'error': None}
