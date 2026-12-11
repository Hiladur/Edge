import io, json, os, sys, tempfile, time, unittest, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import cg_pro


class Resp(io.BytesIO):
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        cg_pro.STATE = d + "/s.json"; cg_pro.LOG = d + "/l.log"
        os.environ["COINGECKO_API_KEY"] = "k-test"
        os.environ.pop("CG_PRO_DISABLE", None); os.environ.pop("CG_PRO_UNTIL", None); os.environ["CG_DAILY_CAP"] = "5"
        self.calls = []
        self.mode = "ok"
        def fake(req, *a, **k):
            u = req.full_url if hasattr(req, "full_url") else req
            self.calls.append((u, dict(req.header_items()) if hasattr(req, "header_items") else {}))
            if u.endswith("/key"): return Resp(json.dumps({"current_remaining_monthly_calls": 100000}).encode())
            if self.mode == "ok": return Resp(b'{"data":[]}')
            raise urllib.error.HTTPError(u, self.mode, "x", {}, io.BytesIO(b"quota monthly" if self.mode == 429 else b""))
        self.fake = fake

    def go(self, path="networks/solana/new_pools?page=1"):
        return cg_pro.maybe_pro(self.fake, urllib.request.Request(cg_pro.GT_PREFIX + path, headers={"Accept": "x"}), (), {}, {}, "t.py", "high")

    def test_rewrite_and_header(self):
        r = self.go()
        self.assertEqual(r.read(), b'{"data":[]}')
        u, h = [c for c in self.calls if not c[0].endswith("/key")][0]
        self.assertEqual(u, "https://pro-api.coingecko.com/api/v3/onchain/networks/solana/new_pools?page=1")
        self.assertEqual(h.get("X-cg-pro-api-key"), "k-test")


    def test_403_disables_then_fallback(self):
        self.mode = 403
        self.assertIsNone(self.go())
        self.mode = "ok"
        n = len(self.calls)
        self.assertIsNone(self.go())     # disabled for 1h: no pro attempt
        self.assertEqual(len(self.calls), n)
        self.assertEqual(open(cg_pro.LOG).read().count('"pro_disabled"'), 1)


    def test_after_until(self):
        os.environ["CG_PRO_UNTIL"] = "2020-01-01"
        self.assertIsNone(self.go()); self.assertEqual(self.calls, [])

    def test_no_key_and_kill(self):
        os.environ["CG_PRO_DISABLE"] = "1"; self.assertIsNone(self.go())
        del os.environ["CG_PRO_DISABLE"]; os.environ.pop("COINGECKO_API_KEY"); self.assertIsNone(self.go())

    def test_non_gt_and_post(self):
        self.assertIsNone(cg_pro.maybe_pro(self.fake, "https://api.dexscreener.com/x", (), {}, {}, "", "normal"))
        self.assertIsNone(cg_pro.maybe_pro(self.fake, urllib.request.Request(cg_pro.GT_PREFIX + "x", data=b"1"), (), {}, {}, "", "normal"))

    def test_day_cap_from_credits(self):
        os.environ["CG_DAILY_CAP"] = "23000"
        self.go()
        d = json.load(open(cg_pro.STATE))
        days = cg_pro._days_left(cg_pro._today())   # bundle #4A item 9a: no CG_PRO_UNTIL end date; billing-month days left
        self.assertEqual(d["day_cap"], min(23000, 100000 // max(1, days)))

    def test_key_not_logged(self):
        self.go(); self.mode = 403; self.go()
        self.assertNotIn("k-test", open(cg_pro.LOG).read()); self.assertNotIn("k-test", open(cg_pro.STATE).read())

if __name__ == "__main__": unittest.main()
