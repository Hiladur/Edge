"""b2_flags: one place to read every bundle #2 flag (COMPLETE, do not rewrite; extend FLAGS only).

Order: env var (exact name, "1"/"0"/"true"/"false") > JSON file > default below.
JSON file: $B2_FLAGS_PATH or $DESK_DATA/b2_flags.json, e.g. {"VOL_FLOORS_LIVE": 0}.
A kill-switch FILE named <FLAG>_OFF next to the JSON file forces the flag to 0 (no restart: read on each call,
cached 30 s). Unknown names raise KeyError so typos fail in tests.
*_LIVE flags of NOT-APPROVED items (3, 4) and of shadow-first items (8, 10, 12) default to 0 and must stay 0
until the owner says yes; Grok flips them, never Claude.
"""
import json
import os
import time

FLAGS = {
    # item 1 + 5  winning wallets (approved)
    "WINNERS_ENABLED": 1, "WINNERS_CG_FIRST": 1,
    # item 2  GT -> DexScreener shim (conditional; OFF)
    "GT_DS_SHIM": 0, "GT_PATHCLASS_LOG": 0,
    # item 3  confluence source quality (NOT approved: shadow log only)
    "CONF_QUALITY_SHADOW": 1, "CONF_QUALITY_LIVE": 0,
    # item 4  CG rug-risk line (NOT approved: shadow log only)
    "RUGRISK_SHADOW": 1, "RUGRISK_LIVE": 0,
    # item 6  PINO catalyst work (approved)
    "CATALYST_DETECTOR": 1, "CATALYST_WAIT_CARDS": 1, "REVIVAL_WATCH": 1, "CATALYST_WIDE_SHADOW": 1,
    # item 7  bug fixes (approved)
    "IDEAS_STRICT_TICKER": 1, "MAJOR_PREFER": 1, "IDEAS_TEXT_STORE": 1, "MCAP_SANITY": 1,
    # item 8  X watch scope (approved, shadow first 24h)
    "XWATCH_SCOPE_SHADOW": 1, "XWATCH_SCOPE_LIVE": 0, "THESIS_LOG": 1,
    # item 9  bug fixes (approved)
    "REG_GAP_WATCH": 1, "GRADE_REASONS": 1, "LOOKALIKE_GUARD": 1, "HISTORY_FALLBACK": 1,
    # item 10 volume / confluence floors (approved 10 Dec 3:38 PM IST, 24h shadow first)
    "VOL_FLOORS_SHADOW": 1, "VOL_FLOORS_LIVE": 0,
    # item 11 utility facts line (approved)
    "UTILITY_FACTS": 1,
    # item 12 unproven-tech rule (approved, 24h shadow first)
    "UNPROVEN_TECH_SHADOW": 1, "UNPROVEN_TECH_LIVE": 0,
    # ---- bundle #3 (10 Dec 2026). *_LIVE of criteria items default 0 (shadow first); fixes may default 1.
    # item 1  MCG Live from the server
    "MCG_SERVER_SHADOW": 1, "MCG_SERVER_LIVE": 0,
    "MCG_MISSED_RELAY_SHADOW": 1, "MCG_MISSED_RELAY_LIVE": 0,
    "MCG_RECAP_SHADOW": 1, "MCG_RECAP_LIVE": 0,
    # item 2  first-look top line (owner: must ship -> live on deploy; kill file FIRSTLOOK_LIVE_OFF)
    "FIRSTLOOK_SHADOW": 1, "FIRSTLOOK_LIVE": 1,
    # item 3  Ink in the Fomo map (display fix)
    "FOMO_INK": 1,
    # item 4 / 8m  headline vs Action consistency
    "HEADLINE_ACTION_SHADOW": 1, "HEADLINE_ACTION_LIVE": 0,
    # item 5  wallet intel fixes
    "WI_KILLFILE_FIRST": 1, "WI_DATA_KEYS": 1, "WI_PENDING_RECHECK": 1,
    # item 6  health check ledger_loop
    "HEALTH_LEDGER_DEDUPE": 1,
    # item 7  wallet intel peak liquidity
    "WI_PEAK_LIQ_SHADOW": 1, "WI_PEAK_LIQ_LIVE": 0, "WI_LP_PULLED_RUG_SHADOW": 1,
    # item 8  approved rule list. 8a $50k floor defaults LIVE: addendum item 12 (owner, 10 Dec 9:43 PM IST).
    "RULE_MCAP_FLOOR_50K_SHADOW": 1, "RULE_MCAP_FLOOR_50K_LIVE": 1,
    "RULE_DIGEST_RUG_DEAD_SHADOW": 1, "RULE_DIGEST_RUG_DEAD_LIVE": 0,
    "RULE_FIRST_SEEN_CARD_SHADOW": 1, "RULE_FIRST_SEEN_CARD_LIVE": 0,
    "RULE_CONSOLIDATION_CARD_SHADOW": 1, "RULE_CONSOLIDATION_CARD_LIVE": 0,
    "RULE_SUPPORT_SOURCE_SHADOW": 1, "RULE_SUPPORT_SOURCE_LIVE": 0,
    "RULE_PULLBACK_WORDING_SHADOW": 1, "RULE_PULLBACK_WORDING_LIVE": 0,
    "RULE_GREEN_STREAK_CHECK_SHADOW": 1, "RULE_GREEN_STREAK_CHECK_LIVE": 0,
    "RULE_SM_BUYNOW_STRICT_SHADOW": 1, "RULE_SM_BUYNOW_STRICT_LIVE": 0,
    "RULE_SNIPER_LINE_SHADOW": 1, "RULE_SNIPER_LINE_LIVE": 0,
    "RULE_WIDE_STOP_SHADOW": 1, "RULE_WIDE_STOP_LIVE": 0,
    "RULE_HIDE_LOW_RR_SHADOW": 1, "RULE_HIDE_LOW_RR_LIVE": 0,
    "RULE_THIN_LIQ_SHADOW": 1, "RULE_THIN_LIQ_LIVE": 0,
    # addendum items 10-13
    "FLOOR_CARD_FIX": 1,
    "STOCK_TOKEN_FILTER_SHADOW": 1, "STOCK_TOKEN_FILTER_LIVE": 0,
    "DIGEST_LINE_FIX": 1,
    "SUPPORT_BOUNCE_V2_SHADOW": 1, "SUPPORT_BOUNCE_V2_LIVE": 0,
    # ---- bundle #4A (11 Dec 2026). FIX items default 1 (kill file <FLAG>_OFF restores today's output); criteria items shadow.
    # item 1  LP verdict / flag clearing / 1h volume
    "LP_CLEAR_PROOF_SHADOW": 1, "LP_CLEAR_PROOF_LIVE": 0,
    "LP_VERDICT_ONE_LINE": 1, "VOL1H_ZERO_FIX": 1,
    # item 2  stops
    "STOP_MIN_1PCT": 1, "STOP_BUFFER_SHADOW": 1, "STOP_BUFFER_LIVE": 0,
    # item 3  fake volume is a warning
    "FAKE_VOL_WARN_SHADOW": 1, "FAKE_VOL_WARN_LIVE": 0,
    # item 4  LP/MC both ways
    "LIQ_RATIO_SHADOW": 1, "LIQ_RATIO_LIVE": 0,
    # item 5  dev single-sided sell wall
    "SELL_WALL_SHADOW": 1, "SELL_WALL_LIVE": 0,
    # item 7  health: Helius paid plan label
    "HEALTH_HELIUS_PAID": 1,
    # item 8  Trade ideas alpha without a CA (Gemini)
    "IDEAS_ALPHA_GEMINI_SHADOW": 1, "IDEAS_ALPHA_GEMINI_LIVE": 0,
    # item 9b shadow-log fixes
    "SHADOW_LOG_FIXES": 1,
    # item 10 Token Intelligence Brief lines
    "TIB_ONE_VOICE_SHADOW": 1, "TIB_ONE_VOICE_LIVE": 0,
    "TIB_WHY_NOW_SHADOW": 1, "TIB_WHY_NOW_LIVE": 0,
    "TIB_VERDICT_SHADOW": 1, "TIB_VERDICT_LIVE": 0,
    "TIB_SM_PCT_SHADOW": 1, "TIB_SM_PCT_LIVE": 0,
    # ---- bundle #4B (11 Dec 2026): new signals, all shadow except item 5 (owner-approved live). Kill file <FLAG>_OFF.
    # item 3  X client (string provider switch X_PROVIDER lives in the X client config: b2_flags is bool-only)
    "X_CLIENT_ENABLED": 1, "X_QUOTA_WARN": 1,
    "X_FALLBACK_TWITTERAPIS": 0,          # code default off; the live b2_flags.json turns the 2nd fallback (twitter-api45, free) on
    # global Helius monthly guard (8M of the 10M plan, all modules): FIX, default on; kill HELIUS_GUARD_OFF
    "HELIUS_GUARD": 1,
    "X_FALLBACK_TWITTERAPIS_COM": 0,      # 3rd fallback TwitterAPIs.com (live b2_flags.json turns it on, ~20 calls/day)
    # item 4  soft liquidity score
    "LIQ_SCORE_SHADOW": 1, "LIQ_SCORE_LIVE": 0,
    # item 5  near-floor radar (owner approved live; kill NEAR_FLOOR_RADAR_LIVE_OFF)
    "NEAR_FLOOR_RADAR_LIVE": 1, "NEAR_FLOOR_RADAR_SHADOW": 1,
    # item 1  conviction v2
    "CONVICTION_V2_SHADOW": 1, "CONVICTION_V2_LIVE": 0,
    # item 2  dev commitment (polling) + X buzz; webhook receiver code inert
    "DEVCOMMIT_SHADOW": 1, "DEVCOMMIT_LIVE": 0, "DEVCOMMIT_RX_ENABLED": 0,
    "X_BUZZ_SHADOW": 1, "X_BUZZ_LIVE": 0,
    # item 7  group-chat Gemini thesis filter (does nothing while tg_ideas/groups.json is empty)
    "GROUP_IDEAS_SHADOW": 1, "GROUP_IDEAS_LIVE": 0,
    # shared with bundle #4A (samples to 📊 Reports): one copy only (live value in b2_flags.json)
    "B4_SAMPLES_POST": 0,
}

_CACHE = {"ts": 0.0, "data": {}, "path": None}
_TTL = 30.0


def _path():
    return os.environ.get("B2_FLAGS_PATH") or os.path.join(os.environ.get("DESK_DATA", "./data"), "b2_flags.json")


def _load():
    p = _path()
    now = time.time()
    if _CACHE["path"] == p and now - _CACHE["ts"] < _TTL:
        return _CACHE["data"]
    data = {}
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            data = raw
    except (OSError, ValueError):
        data = {}
    _CACHE.update(ts=now, data=data, path=p)
    return data


def _truthy(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def reset_cache():
    _CACHE.update(ts=0.0, data={}, path=None)


def flag(name: str) -> bool:
    if name not in FLAGS:
        raise KeyError(name)
    off = os.path.join(os.path.dirname(_path()), name + "_OFF")
    if os.path.exists(off):
        return False
    if name in os.environ:
        return _truthy(os.environ[name])
    data = _load()
    if name in data:
        return _truthy(data[name])
    return bool(FLAGS[name])
