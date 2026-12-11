"""cg_pro: CoinGecko Pro (Analyst) onchain switch for GeckoTerminal calls (10 Dec 2026).

Loaded lazily by gt_netguard.urlopen (only when COINGECKO_API_KEY is in the environment). For a GET to
https://api.geckoterminal.com/api/v2/<path> it tries https://pro-api.coingecko.com/api/v3/onchain/<path>
(same JSON:API shape, header x-cg-pro-api-key) and returns the response. Returning None means "use the
free GeckoTerminal path unchanged" (the normal netguard slot limiter), which happens when:
  * no key / CG_PRO_DISABLE=1 / config.json {"cg_pro": false}           (kill switches)
  * today (IST) is after CG_PRO_UNTIL, only when that env var is set     (plan expiry; unset = no end date, bundle #4A item 9a:
                                                                          the owner keeps the Analyst plan after 1 Jan 2027)
  * the daily credit counter reached the cap, or the 450/min limiter is full
  * pro answered 401/402/403 (pro disabled 1 h), monthly quota 429 (6 h), rate-limit 429 (60 s),
    5xx / network error (3 in a row -> 5 min), or 400/404 (this call only)
Daily cap = min(CG_DAILY_CAP (default 23000), credits_left_at_start_of_day // days_left), days_left = days left in the current
billing month (reset date from /key when it returns one, else the calendar month), capped by CG_PRO_UNTIL when that is set.
Unused credits raise the next day's cap (carry-over, CTR-227).
The key is never logged. State: $DESK_DATA/cg_pro_state.json, log: $DESK_DATA/cg_pro.log.
No alert criteria, thresholds or response contents are changed.
"""
import atexit
import datetime
import fcntl
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

GT_PREFIX = "https://api.geckoterminal.com/api/v2/"
PRO_PREFIX = "https://pro-api.coingecko.com/api/v3/onchain/"
KEY_URL = "https://pro-api.coingecko.com/api/v3/key"
STATE = os.path.join(os.environ.get("DESK_DATA", "./data"), "cg_pro_state.json")
LOG = os.path.join(os.environ.get("DESK_DATA", "./data"), "cg_pro.log")
LOG_MAX = 20_000_000
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
PER_MIN = 450            # pro limit is 500/min
REFRESH_S = 1800         # /key refresh cadence
PRO_NETS = {"solana", "eth", "bsc", "base", "robinhood", "elysium", "arbitrum", "monad", "arc", "ink"}   # verified on /onchain/networks 10 Dec 2026 (ink added 10 Dec, verified)
LOW_SHARE = 0.8          # low-tier (shadow) progs stop using pro after 80% of the day's cap
# 11 Dec cgbudget: pacing. A day's cap is released along the IST day instead of first-come-first-served, so the
# alert-card scanners never starve in the evening. Cumulative spend limit by tier = cap * min(1, day_fraction + slack).
PACE_SLACK = {"high": 1.0, "normal": 0.15, "low": 0.05}
PACE_HIGH = {"runner.py", "oxo_watch.py", "early_scan.py", "dip_entry.py"}          # live buy / launch card paths
PACE_LOW = {"dipbuy_shadow.py", "bsc_shadow.py", "topplays_shadow.py", "laura_rules.py", "cex_listing_shadow.py",
            "healthcheck.py", "older_scan.py", "outcome_ledger.py", "floor_tracker.py", "b2_rugrisk.py",
            "prefilter_ohlcv.py", "ledger_cohort.py"}               # shadow / study / background


def _pace_tier(prog, tier, conf):
    """Map (prog, netguard tier) to a pacing tier. config.json may override with cg_pace_high / cg_pace_low lists."""
    try:
        hi = set((conf or {}).get("cg_pace_high") or PACE_HIGH) | set((conf or {}).get("high_progs") or [])
        lo = set((conf or {}).get("cg_pace_low") or PACE_LOW) | set((conf or {}).get("low_progs") or [])
    except Exception:
        hi, lo = PACE_HIGH, PACE_LOW
    if prog in hi:
        return "high"
    if prog in lo or tier == "low":
        return "low"
    return "normal"


def _pace_on(conf):
    return not os.environ.get("CG_PACE_OFF") and (conf or {}).get("cg_pace") is not False


def _day_fraction():
    n = datetime.datetime.now(IST)
    return (n.hour * 3600 + n.minute * 60 + n.second) / 86400.0

_P = {"pro": 0, "fallback": 0, "pro_429": 0, "pro_err": 0, "skipped": 0}
_SKIP_LOGGED = set()
_atexit_set = False


def _now():
    return time.time()


def _today():
    return datetime.datetime.now(IST).date()


def _until():
    """CG_PRO_UNTIL as a date, or None (no end date) when unset. bundle #4A item 9a: the default was 2026-12-31.
    A set but unreadable value keeps the old safe behaviour (stop after 31 Dec 2026)."""
    v = os.environ.get("CG_PRO_UNTIL")
    if not v:
        return None
    try:
        return datetime.date.fromisoformat(v)
    except Exception:
        return datetime.date(2026, 12, 31)


def _expired(today=None):
    u = _until()
    return u is not None and (today or _today()) > u


def _days_left(today=None, reset=None):
    """Days left in the billing month, today included: until the /key reset date when known, else the calendar month end;
    never past CG_PRO_UNTIL when that is set."""
    today = today or _today()
    end = None
    if reset:
        try:
            end = datetime.date.fromisoformat(str(reset)[:10]) - datetime.timedelta(days=1)
            if end < today:
                end = None
        except Exception:
            end = None
    if end is None:
        nxt = (today.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
        end = nxt - datetime.timedelta(days=1)
    u = _until()
    if u is not None and u < end:
        end = u
    return max(1, (end - today).days + 1)


def _cap_env():
    try:
        return int(os.environ.get("CG_DAILY_CAP", "23000"))
    except Exception:
        return 23000


def _log(rec):
    try:
        rec.setdefault("ts", round(_now(), 1))
        rec.setdefault("pid", os.getpid())
        if os.path.exists(LOG) and os.path.getsize(LOG) > LOG_MAX:
            os.replace(LOG, LOG + ".1")
        fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o664)
        try:
            os.write(fd, (json.dumps(rec) + "\n").encode())
        finally:
            os.close(fd)
    except Exception:
        pass


def _summary():
    if _P["pro"] or _P["fallback"] or _P["pro_429"] or _P["pro_err"]:
        _log({"ev": "run_summary", "prog": os.path.basename(sys.argv[0] or ""), **_P})


class _State:
    def __init__(self):
        self.f = open(STATE, "a+")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        self.f.seek(0)
        try:
            self.d = json.loads(self.f.read() or "{}")
        except Exception:
            self.d = {}

    def save(self):
        self.f.seek(0)
        self.f.truncate()
        self.f.write(json.dumps(self.d))
        self.f.flush()

    def close(self):
        try:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        finally:
            self.f.close()


def _refresh_key(orig_urlopen, key, d, day):
    """Update credits_left / day cap from GET /key. Caller holds the state lock. Never raises."""
    try:
        req = urllib.request.Request(KEY_URL, headers={"x-cg-pro-api-key": key, "User-Agent": "cg_pro/1.0"})
        with orig_urlopen(req, timeout=5) as r:
            kd = json.loads(r.read().decode("utf-8", "replace"))
        left = kd.get("current_remaining_monthly_calls")
        reset = next((kd.get(x) for x in ("monthly_reset_date", "next_reset_date", "reset_date", "billing_cycle_end") if kd.get(x)), None)
        if isinstance(left, int):
            d["credits_left"] = left
            d["key_ts"] = _now()
            if d.get("cap_day") != day:       # first refresh of the IST day fixes that day's allowance
                days_left = _days_left(_today(), reset)
                d["cap_day"] = day
                d["day_cap"] = max(0, min(_cap_env(), left // days_left))
            return True
    except Exception:
        pass
    d["key_ts"] = _now() - REFRESH_S + 300      # retry in ~5 min
    return False


def _reserve(orig_urlopen, key, tier, ptier=None, pace=False):
    """Return (ok, reason). Reserves one credit in the persisted daily counter."""
    day = _today().isoformat()
    st = _State()
    try:
        d = st.d
        now = _now()
        if d.get("day") != day:
            d.update({"day": day, "n": 0, "fallback": 0, "p429": 0, "perr": 0, "capskip": 0, "starts": [],
                      "paceskip": 0, "paceskip_by": {}, "by_prog": {}})
        if d.get("cap_day") != day or now - d.get("key_ts", 0) > REFRESH_S:
            _refresh_key(orig_urlopen, key, d, day)
        if d.get("cap_day") != day:               # /key unreachable on a new day: use the env cap, never more
            d["cap_day"] = day
            d["day_cap"] = _cap_env()
        cap = int(d.get("day_cap", _cap_env()))
        if d.get("credits_left", 10 ** 9) < 200:
            d["disabled_until"] = now + 3600
            d["disabled_reason"] = "credits_left<200"
        if now < float(d.get("disabled_until") or 0):
            st.save()
            return False, "disabled:" + str(d.get("disabled_reason"))
        if int(d["n"]) >= cap or (tier == "low" and int(d["n"]) >= LOW_SHARE * cap):
            d["capskip"] = int(d.get("capskip", 0)) + 1
            st.save()
            return False, "cap"
        if pace and ptier in ("normal", "low"):
            lim = cap * min(1.0, _day_fraction() + PACE_SLACK[ptier])
            if int(d["n"]) >= lim:
                d["paceskip"] = int(d.get("paceskip", 0)) + 1
                d.setdefault("paceskip_by", {})
                d["paceskip_by"][ptier] = int(d["paceskip_by"].get(ptier, 0)) + 1
                st.save()
                return False, "pace"
        starts = [t for t in d.get("starts", []) if now - t < 60]
        if len(starts) >= PER_MIN:
            d["starts"] = starts
            st.save()
            return False, "minute"
        starts.append(now)
        d["starts"] = starts
        d["n"] = int(d["n"]) + 1
        if pace:
            byp = d.setdefault("by_prog", {})
            pk = os.path.basename(sys.argv[0] or "") or "?"
            byp[pk] = int(byp.get(pk, 0)) + 1
        st.save()
        return True, ""
    finally:
        st.close()


def _event(kind, **kw):
    """Update shared counters / disable window after a call; log disable events once (state-level)."""
    try:
        st = _State()
        try:
            d = st.d
            if kind == "fallback":
                d["fallback"] = int(d.get("fallback", 0)) + 1
            if kind == "429":
                d["p429"] = int(d.get("p429", 0)) + 1
            if kind == "err":
                d["perr"] = int(d.get("perr", 0)) + 1
            if kind == "ok":
                d["consec_err"] = 0
            if kind == "disable":
                until = _now() + kw["secs"]
                if until > float(d.get("disabled_until") or 0):
                    d["disabled_until"] = until
                    d["disabled_reason"] = kw["reason"]
                    _log({"ev": "pro_disabled", "reason": kw["reason"], "secs": kw["secs"]})
            if kind == "neterr":
                d["consec_err"] = int(d.get("consec_err", 0)) + 1
                if d["consec_err"] >= 3:
                    d["disabled_until"] = _now() + 300
                    d["disabled_reason"] = "3 consecutive errors"
                    d["consec_err"] = 0
                    _log({"ev": "pro_disabled", "reason": "3 consecutive errors", "secs": 300})
            st.save()
        finally:
            st.close()
    except Exception:
        pass


def maybe_pro(orig_urlopen, url, a, k, conf=None, prog="", tier="normal"):
    """Return a response from CoinGecko Pro, or None to let the caller use free GeckoTerminal."""
    global _atexit_set
    try:
        key = os.environ.get("COINGECKO_API_KEY")
        if not key or os.environ.get("CG_PRO_DISABLE") or (conf or {}).get("cg_pro") is False:
            return None
        if _expired():
            return None
        is_req = isinstance(url, urllib.request.Request)
        full = url.full_url if is_req else str(url)
        if not full.startswith(GT_PREFIX):
            return None
        if (a and a[0] is not None) or k.get("data") is not None or (is_req and url.data is not None):
            return None
        if not _atexit_set:
            _atexit_set = True
            atexit.register(_summary)
        _pace = _pace_on(conf)
        _prog = os.path.basename(sys.argv[0] or "")
        ok, why = _reserve(orig_urlopen, key, tier, _pace_tier(_prog, tier, conf) if _pace else None, _pace)
        if not ok:
            _P["skipped"] += 1
            return None
        hdrs = dict(url.header_items()) if is_req else {}
        hdrs.setdefault("User-Agent", "cg_pro/1.0")
        hdrs.setdefault("Accept", "application/json;version=20230302")
        hdrs["x-cg-pro-api-key"] = key
        req = urllib.request.Request(PRO_PREFIX + full[len(GT_PREFIX):], headers=hdrs)
        t0 = _now()
        try:
            resp = orig_urlopen(req, *a, **k)
            _P["pro"] += 1
            _event("ok")
            _log({"prog": os.path.basename(sys.argv[0] or ""), "status": getattr(resp, "status", 200),
                  "dt": round(_now() - t0, 2)})
            return resp
        except urllib.error.HTTPError as e:
            code = e.code
            body = ""
            try:
                body = (e.read() or b"")[:300].decode("utf-8", "replace").lower()
            except Exception:
                pass
            if code == 404 and full[len(GT_PREFIX):].split("/")[0] == "networks" and \
                    full[len(GT_PREFIX):].split("/")[1] in PRO_NETS:
                # genuine "not found" on a network pro supports: pass it to the caller like GT would (saves a free GT slot)
                _log({"prog": os.path.basename(sys.argv[0] or ""), "status": 404})
                raise urllib.error.HTTPError(e.url, 404, "Not Found", e.headers, io.BytesIO(body.encode()))
            _P["fallback"] += 1
            _log({"prog": os.path.basename(sys.argv[0] or ""), "status": code, "fallback": 1})
            _event("fallback")
            if code in (401, 402, 403):
                _event("disable", secs=3600, reason="http %d" % code)
            elif code == 429:
                _P["pro_429"] += 1
                _event("429")
                if "quota" in body or "monthly" in body or "credit" in body or "10005" in body or "10006" in body:
                    _event("disable", secs=6 * 3600, reason="monthly quota")
                else:
                    _event("disable", secs=60, reason="pro rate limit 429")
            elif code >= 500:
                _P["pro_err"] += 1
                _event("err")
                _event("neterr")
            return None            # 400/404/other: free GT answers this call
        except Exception as e:
            _P["pro_err"] += 1
            _P["fallback"] += 1
            _log({"prog": os.path.basename(sys.argv[0] or ""), "status": type(e).__name__, "fallback": 1})
            _event("err")
            _event("neterr")
            _event("fallback")
            return None
    except urllib.error.HTTPError:
        raise
    except Exception:
        return None


PRO_ROOT = "https://pro-api.coingecko.com/api/v3/onchain/"


def pro_get(path, prog="", tier="low", timeout=8, _urlopen=None):
    """Bundle #2 items 1/4/5: GET a CoinGecko Pro onchain path that has no GeckoTerminal twin
    (wallets/<addr>/pnl, tokens/<ca>/top_traders, top_holders, pools/<p>/liquidity_events).
    `path` is relative to /api/v3/onchain/ (a leading 'onchain/' or '/' is stripped). Same daily budget
    (_reserve) and the same 401/402/403 / 429 / 5xx handling as maybe_pro. Returns parsed JSON, or None on any
    failure, kill switch, cap or after CG_PRO_UNTIL. A 400/404 returns {'status': {'error_code': code}} so
    callers can mark an endpoint unsupported without retrying. The key travels only in the header and is never
    logged."""
    try:
        key = os.environ.get("COINGECKO_API_KEY")
        if not key or os.environ.get("CG_PRO_DISABLE") or _expired():
            return None
        p = str(path or "").lstrip("/")
        if p.startswith("onchain/"):
            p = p[len("onchain/"):]
        if not p or "://" in p:
            return None
        op = _urlopen or urllib.request.urlopen
        ok, why = _reserve(op, key, tier, "low" if tier == "low" else "normal", _pace_on(None))
        if not ok:
            _P["skipped"] += 1
            return None
        req = urllib.request.Request(PRO_ROOT + p, headers={"x-cg-pro-api-key": key, "User-Agent": "cg_pro/1.0",
                                                           "Accept": "application/json"})
        try:
            with op(req, timeout=timeout) as r:
                js = json.loads(r.read().decode("utf-8", "replace"))
            _P["pro"] += 1
            _event("ok")
            _log({"prog": prog, "ev": "pro_get", "status": 200})
            return js
        except urllib.error.HTTPError as e:
            code = e.code
            body = ""
            try:
                body = (e.read() or b"")[:300].decode("utf-8", "replace").lower()
            except Exception:
                pass
            _log({"prog": prog, "ev": "pro_get", "status": code})
            if code in (400, 404):
                return {"status": {"error_code": code}}
            if code in (401, 402, 403):
                _event("disable", secs=3600, reason="http %d" % code)
            elif code == 429:
                _P["pro_429"] += 1
                _event("429")
                if "quota" in body or "monthly" in body or "credit" in body or "10005" in body or "10006" in body:
                    _event("disable", secs=6 * 3600, reason="monthly quota")
                else:
                    _event("disable", secs=60, reason="pro rate limit 429")
            elif code >= 500:
                _P["pro_err"] += 1
                _event("err")
                _event("neterr")
            return None
        except Exception as e:
            _P["pro_err"] += 1
            _log({"prog": prog, "ev": "pro_get", "status": type(e).__name__})
            _event("err")
            _event("neterr")
            return None
    except Exception:
        return None
