"""Bundle #4A test setup (keeps the bundle #3 session guard).

* Session guard: tempfile.tempdir / TMPDIR point at a session dir under pytest's basetemp, and the run FAILS if new tmp*
  entries appear in the real temp dir (leaked mkdtemp/mkstemp). Tests use tmp_path only.
* Every path a module reads or writes is moved into tmp_path (flags, shadow logs, relay DB, mentions, Cielo buys, state).
* No network: socket connect fails the test. No Telegram: enqueue is always a fake.
* SQLite connections opened by a test are closed after it (ResourceWarning under -W error).
"""
import os
import socket
import sqlite3
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, 'desk'), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)
# test-only copies of unchanged live modules the edited files import (alert_context.py); after ROOT, so a real one wins
FIX = os.path.join(HERE, 'fixtures')
if FIX not in sys.path:
    sys.path.append(FIX)

_REAL_TMP = tempfile.gettempdir()


def _tmp_entries():
    try:
        return {n for n in os.listdir(_REAL_TMP) if n.startswith('tmp')}
    except OSError:
        return set()


_BEFORE = _tmp_entries()


@pytest.fixture(scope='session', autouse=True)
def _session_tmp(tmp_path_factory):
    d = tmp_path_factory.getbasetemp() / 'session_tmp'
    d.mkdir(exist_ok=True)
    old_dir, old_env = tempfile.tempdir, os.environ.get('TMPDIR')
    tempfile.tempdir = str(d)
    os.environ['TMPDIR'] = str(d)
    yield d
    tempfile.tempdir = old_dir
    if old_env is None:
        os.environ.pop('TMPDIR', None)
    else:
        os.environ['TMPDIR'] = old_env


def leaked_tmp():
    return sorted(_tmp_entries() - _BEFORE)


def pytest_sessionfinish(session, exitstatus):
    new = leaked_tmp()
    if new:
        print('\nTMP GUARD: tests leaked %d tmp* entries into %s: %s' % (len(new), _REAL_TMP, new[:10]))
        session.exitstatus = 1


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    flags = tmp_path / 'flags' / 'b2_flags.json'
    flags.parent.mkdir()
    env = {
        'B2_FLAGS_PATH': flags,
        'B3_SHADOW_DIR': tmp_path / 'shadow' / 'bundle3',
        'B4_SHADOW_DIR': tmp_path / 'shadow' / 'bundle4',
        'B3_RELAY_DB': tmp_path / 'relay.sqlite',
        'SHADOW_LOG_DISABLE': '1',
        'LPMINT_SHADOW_DISABLE': '1',
    }
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    for k in ('HELIUS_API_KEY', 'COINGECKO_API_KEY', 'ALCHEMY_API_KEY', 'GEMINI_API_KEY', 'TG_ALERT_BOT_TOKEN',
              'CG_PRO_UNTIL', 'CG_PRO_DISABLE', 'HELIUS_PLAN_CREDITS_MONTH', 'TWEETAPI_KEY', 'TWITTERAPIS_KEY'):
        monkeypatch.delenv(k, raising=False)
    import b2_flags
    b2_flags.reset_cache()
    for name in list(b2_flags.FLAGS):
        monkeypatch.delenv(name, raising=False)
    import b4_common
    b4_common._SEEN.clear()
    b4_common._CAPPED.clear()

    def no_net(*a, **k):
        raise AssertionError('network access in tests')
    monkeypatch.setattr(socket.socket, 'connect', no_net)
    monkeypatch.setattr(socket, 'create_connection', no_net)
    yield
    b2_flags.reset_cache()


@pytest.fixture(autouse=True)
def _close_sqlite(monkeypatch):
    opened = []
    real = sqlite3.connect

    def tracking(*a, **k):
        con = real(*a, **k)
        opened.append(con)
        return con
    monkeypatch.setattr(sqlite3, 'connect', tracking)
    yield
    for con in opened:
        try:
            con.close()
        except Exception:
            pass
