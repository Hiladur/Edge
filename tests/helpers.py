"""Shared test helpers for bundle #4A."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def fixture_path(name):
    for d in (os.path.join(HERE, 'fixtures'), ROOT):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(name)


def cards():
    with open(fixture_path('fixture_b4_cards.json'), encoding='utf-8') as f:
        return json.load(f)


def card(id_):
    return next(c for c in cards() if c['id'] == id_)


def soft_rows():
    with open(fixture_path('fixture_soft_signal_rows.json'), encoding='utf-8') as f:
        return json.load(f)


def set_flags(**flags):
    """Write flags into the test's b2_flags.json (B2_FLAGS_PATH) and drop the 30 s cache."""
    import b2_flags
    p = os.environ['B2_FLAGS_PATH']
    data = {}
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            data = json.load(f)
    data.update({k: int(v) for k, v in flags.items()})
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    b2_flags.reset_cache()


def kill(flag):
    import b2_flags
    open(os.path.join(os.path.dirname(os.environ['B2_FLAGS_PATH']), flag + '_OFF'), 'w').close()
    b2_flags.reset_cache()


def shadow(item):
    import b4_common
    return b4_common.read_shadow(item)


def row(text, **kw):
    r = {'id': kw.pop('id', 1), 'source': kw.pop('source', 'pump'), 'text': text, 'ca': kw.pop('ca', None),
         'created': kw.pop('created', None)}
    r.update(kw)
    return r


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()
