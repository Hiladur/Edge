"""Items 12 + 13 (bundle #3): no URL printed twice on any card or digest. Flag DIGEST_LINE_FIX (1, live).

Seen on 10 Dec: "X (url) (url)" on C digest lines and "NVDA (url) (url)" on the floor holders card. The stored card text
carries a markdown link followed by the same URL again in brackets (`[X](u) (u)`), which the plain-text renderer prints as
"X (u) (u)". relay_lib's renderer (plain_lines / to_html_lines) is not in the pack, so the fix is applied once, at send
time, for every card type (sender.deliver_row) and in the C digest builder: a bracketed / bare URL that repeats the URL
of the link right before it is removed. Display only. Never raises.
"""
from __future__ import annotations

import re

import b3_common as C

_MD_DUP = re.compile(r'(\[[^\]\n]+\]\((https?://[^)\s]+)\))(?:\s*\(\2\)|\s+\2(?=[\s.,;]|$))+')
_PAREN_DUP = re.compile(r'\((https?://[^)\s]+)\)(?:\s*\(\1\))+')
_BARE_DUP = re.compile(r'(?<![(\[])(https?://[^\s)]+)(?:\s+\1)+(?=[\s.,;]|$)')


def dedupe_urls(text):
    """Collapse repeated URLs. Idempotent. Never raises."""
    try:
        if not text or 'http' not in text:
            return text
        prev = None
        out = text
        while prev != out:
            prev = out
            out = _MD_DUP.sub(r'\1', out)
            out = _PAREN_DUP.sub(r'(\1)', out)
            out = _BARE_DUP.sub(r'\1', out)
        return out
    except Exception:
        return text


def apply(text, row=None):
    """Flag-gated (DIGEST_LINE_FIX). Never raises."""
    try:
        if not C.flag('DIGEST_LINE_FIX'):
            return text
        new = dedupe_urls(text)
        if new != text:
            C.shadow_log('urls', 'DIGEST_LINE_FIX', source=C.rget(row, 'source'), ca=C.rget(row, 'ca'),
                         ticker=C.card_ticker(text), before=text[:800], after=new[:800], reason='duplicate url removed')
        return new
    except Exception:
        return text


def repeated_urls(text):
    """URLs that appear more than once in a rendered text (test helper)."""
    urls = re.findall(r'https?://[^\s)\]]+', text or '')
    seen, dup = set(), set()
    for u in urls:
        (dup if u in seen else seen).add(u)
    return dup
