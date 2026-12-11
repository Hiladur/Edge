"""Doubling follow-ups (production rule since 10 Dec 2026, ported from relay_lib.followup_multiple_step).
A follow-up fires at each full multiple of the first alert's market cap: 2x (+100%), 3x (+200%), 4x ... once per step."""
import json, os

FU_EPS = 1e-9
STEP_MIN = 2


def multiple_step(now_mcap, first_mcap):
    try:
        if not now_mcap or not first_mcap or float(first_mcap) <= 0:
            return 0
        return int(float(now_mcap) / float(first_mcap) + FU_EPS)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


class Registry:
    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.d = json.load(f)
        except Exception:
            self.d = {}

    def first_seen(self, ca, mcap, tick, ts):
        if ca not in self.d and mcap:
            self.d[ca] = {"first_mcap": mcap, "tick": tick, "first_ts": ts, "step": 1}
        return self.d.get(ca)

    def due(self, ca, now_mcap):
        """-> step (>=2) when a new follow-up is due, else None."""
        r = self.d.get(ca)
        if not r:
            return None
        k = multiple_step(now_mcap, r["first_mcap"])
        if k >= STEP_MIN and k > r.get("step", 1):
            r["step"] = k
            return k
        return None

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=1)
