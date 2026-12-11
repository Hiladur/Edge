"""HTTP layer for CoinGecko onchain data (new for the Long Tail submission, 12 Dec 2026).

get(path) fetches one GeckoTerminal-style path such as "networks/solana/trending_pools?page=1".
  * COINGECKO_API_KEY set -> CoinGecko Pro onchain API (pro-api.coingecko.com/api/v3/onchain/<path>) through the
    production pacing/budget client cg_pro.py; on any pro miss it falls back to the free public GeckoTerminal API.
  * no key -> free public GeckoTerminal API (api.geckoterminal.com/api/v2/<path>, same JSON:API shape, run by CoinGecko).
  * DESK_REPLAY=1 -> read recorded responses from fixtures/gt/ (no network). DESK_RECORD=1 -> save every response there.
"""
import hashlib, json, os, time, urllib.request

import cg_pro

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.environ.get("DESK_FIXTURES") or os.path.join(os.path.dirname(HERE), "fixtures", "gt")
UA = {"Accept": "application/json", "User-Agent": "longtail-desk/1.0"}
STATS = {"pro": 0, "free": 0, "replay": 0, "errors": 0}


def _fix_path(path):
    return os.path.join(FIX, hashlib.sha1(path.encode()).hexdigest()[:16] + ".json")


def get(path, timeout=15):
    path = path.lstrip("/")
    if os.environ.get("DESK_REPLAY") == "1":
        p = _fix_path(path)
        if os.path.exists(p):
            STATS["replay"] += 1
            with open(p, encoding="utf-8") as f:
                return json.load(f)["body"]
        return None
    js = None
    if os.environ.get("COINGECKO_API_KEY"):
        req = urllib.request.Request(cg_pro.GT_PREFIX + path, headers=UA)
        js = cg_pro.maybe_pro(urllib.request.urlopen, req, (), {"timeout": timeout}, {}, "desk", "high")
        if js is not None and hasattr(js, "read"):          # maybe_pro returns a response object for urlopen callers
            try:
                js = json.loads(js.read().decode("utf-8", "replace"))
            except Exception:
                js = None
        if js is not None and not (isinstance(js, dict) and (js.get("status") or {}).get("error_code")):
            STATS["pro"] += 1
        else:
            js = None
    if js is None:
        try:
            time.sleep(float(os.environ.get("DESK_FREE_GAP_S", "2.1")))   # free GT allows ~30 calls/min
            with urllib.request.urlopen(urllib.request.Request(cg_pro.GT_PREFIX + path, headers=UA), timeout=timeout) as r:
                js = json.loads(r.read().decode("utf-8", "replace"))
            STATS["free"] += 1
        except Exception:
            STATS["errors"] += 1
            return None
    if os.environ.get("DESK_RECORD") == "1" and js is not None:
        os.makedirs(FIX, exist_ok=True)
        with open(_fix_path(path), "w", encoding="utf-8") as f:
            json.dump({"path": path, "body": js}, f)
    return js
