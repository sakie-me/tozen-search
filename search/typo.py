# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Typo tolerance. Used only when the exact search finds nothing: what exists comes before a guess."""

try:   # C prefilter (system package python-rapidfuzz); without it, a slower pure-Python filter
    from rapidfuzz import process as _rf_process
    from rapidfuzz.distance import OSA as _OSA
except ImportError:
    _rf_process = None


def allowed(word):
    """How many slips a word may carry: none under 4 letters, 1 up to 6, 2 beyond."""
    n = len(word)
    return 0 if n < 4 else 1 if n < 7 else 2


def distance(a, b, limit):
    """Edit distance where swapping two letters (dolpihn) costs less than other slips,
    as it is the most common typo; stops early once above `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 0.6)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def close(word, candidate):
    """Distance if `candidate` (or its start, for a word still being typed) is a likely
    misspelling of `word`, else None."""
    k = allowed(word)
    if not k:
        return None
    best = distance(word, candidate, k)
    for cut in (len(word) - 1, len(word), len(word) + 1):   # "dolpi" while typing "dolphin"
        if 0 < cut < len(candidate):
            best = min(best, distance(word, candidate[:cut], k) + 0.5)
    return best if best <= k else None


_groups = {}   # (id of a vocabulary list, word length) -> candidates, built once per index


def _candidates(vocabulary, n, k):
    """Terms grouped once per (vocabulary, length): whole terms of a close length, and the
    distinct starts of longer terms (many terms share a start: compared only once)."""
    key = (id(vocabulary), n)
    if key not in _groups:
        if len(_groups) > 64:
            _groups.clear()
        whole, starts = {}, {}
        for term, weight in vocabulary:
            lt = len(term)
            if lt < n - 2:
                continue
            if abs(lt - n) <= k:
                whole[term] = (weight, _pairs(term))
            for cut in (n - 1, n, n + 1):
                if 0 < cut < lt:
                    start = term[:cut]
                    if weight > starts.get(start, (0, ""))[0]:
                        starts[start] = (weight, term)
        starts = {st: (w, t, _pairs(st)) for st, (w, t) in starts.items()}
        _groups[key] = (whole, starts, vocabulary)   # keeps the list alive: its id stays unique
    return _groups[key][:2]


def _pairs(text):
    return frozenset(text[i:i + 2] for i in range(len(text) - 1))


def correct(word, vocabulary):
    """Best guess for `word` among (term, weight) pairs: fewest slips, then most frequent.
    Same answers as comparing every term, in a few ms instead of up to ~300."""
    k = allowed(word)
    if not k:
        return None
    whole, starts = _candidates(vocabulary, len(word), k)
    if _rf_process:
        return _correct_rf(word, k, whole, starts)
    # Quick filter: one slip breaks at most 3 letter pairs (a swap), so a close term shares
    # at least this many pairs with the word. Only those are compared letter by letter.
    pairs = _pairs(word)
    need = len(pairs) - 3 * k
    best = None
    for term, (weight, tp) in whole.items():
        if term == word or len(pairs & tp) < need:
            continue
        d = distance(word, term, k)
        if d <= k and (best is None or (d, -weight) < (best[0], -best[1])):
            best = (d, weight, term)
    for start, (weight, term, sp) in starts.items():
        if term == word or len(pairs & sp) < need:
            continue
        d = distance(word, start, k) + 0.5   # "dolpi" while typing "dolphin"
        if d <= k and (best is None or (d, -weight) < (best[0], -best[1])):
            best = (d, weight, term)
    return best[2] if best else None


def _correct_rf(word, k, whole, starts):
    """Same answers as below, prefiltered in C. OSA counts a swap as 1 where distance() counts
    0.6, so OSA <= distance + 0.4 per swap: within k <= 2 slips there are at most 3 swaps,
    hence OSA <= k + 1. Nothing within reach is dropped; distance() still decides."""
    best = None
    for table, extra in ((whole, 0.0), (starts, 0.5)):   # starts: "dolpi" while typing "dolphin"
        for cand, _score, _i in _rf_process.extract_iter(word, table.keys(), scorer=_OSA.distance,
                                                          score_cutoff=k + 1):
            weight, term = table[cand][0], (cand if not extra else table[cand][1])
            if term == word:
                continue
            d = distance(word, cand, k) + extra
            if d <= k and (best is None or (d, -weight) < (best[0], -best[1])):
                best = (d, weight, term)
    return best[2] if best else None
