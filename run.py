#!/usr/bin/env python3
"""EDGE (your trench North Star): smart, timely memecoin intel (Solana-first). Usage:
  python run.py scan            one scan pass (DRY_RUN=1 by default: cards print to the console)
  python run.py scan --replay   same, from recorded CoinGecko responses in fixtures/gt (no network, no key)
  python run.py loop            scan every SCAN_INTERVAL_S seconds (default 300)
"""
import os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "desk"))


def _env_file():
    p = os.path.join(HERE, ".env")
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main(argv):
    _env_file()
    os.environ.setdefault("DESK_DATA", os.path.join(HERE, "data"))
    if "--replay" in argv:
        os.environ["DESK_REPLAY"] = "1"
    if "--record" in argv:
        os.environ["DESK_RECORD"] = "1"
    import scan
    cmd = argv[1] if len(argv) > 1 else "scan"
    if cmd == "scan":
        scan.run_once()
    elif cmd == "loop":
        while True:
            scan.run_once()
            time.sleep(int(os.environ.get("SCAN_INTERVAL_S", "300")))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
