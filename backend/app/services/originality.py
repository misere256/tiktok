"""Contrôle d'originalité : compare un texte aux exemples et aux créations passées.

On garde un style (structure, ton, rythme), jamais des phrases. Le contrôle est volontairement simple et
explicable : suites de mots identiques et lignes presque identiques.
"""
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

MAX_RUN = 6  # suite de mots identiques tolérée (au-delà : reprise)
MAX_SHARED = 0.15  # part des groupes de 4 mots déjà présents ailleurs
LINE_RATIO = 0.86
MIN_LINE_WORDS = 5


@dataclass
class Source:
    label: str
    text: str


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", text.replace("'", " "))


def _grams(w: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def _longest_run(a: list[str], b: list[str]) -> list[str]:
    """Plus longue suite commune. Une suite de n mots contient toutes les plus courtes : recherche par dichotomie."""
    lo, hi, best = 0, min(len(a), len(b)), []
    while lo < hi:
        n = (lo + hi + 1) // 2
        theirs = _grams(b, n)
        hit = next((i for i in range(len(a) - n + 1) if tuple(a[i : i + n]) in theirs), None)
        if hit is None:
            hi = n - 1
        else:
            lo, best = n, a[hit : hit + n]
    return best


def _lines(text: str) -> list[str]:
    parts = re.split(r"[\n.!?…]+", text)
    return [p.strip() for p in parts if len(words(p)) >= MIN_LINE_WORDS]


def check(text: str, sources: list[Source]) -> dict:
    """{ok, score 0-1, matches:[{source, kind, excerpt}]} ; score = part reprise la plus élevée."""
    mine = words(text)
    grams = _grams(mine, 4)
    lines = [(line, words(line)) for line in _lines(text)]
    matches, score = [], 0.0
    for src in sources:
        theirs = words(src.text)
        if not theirs or not mine:
            continue
        shared = grams & _grams(theirs, 4)
        ratio = len(shared) / len(grams) if grams else 0.0
        score = max(score, ratio)
        found = []
        if shared:  # sans aucun groupe commun, une longue suite identique est impossible
            run = _longest_run(mine, theirs)
            if len(run) > MAX_RUN:
                found.append({"source": src.label, "kind": "passage", "excerpt": " ".join(run[:30])})
        if not found and ratio > MAX_SHARED and len(shared) >= 3:
            found.append({"source": src.label, "kind": "trop proche", "excerpt": " / ".join(" ".join(g) for g in sorted(shared)[:3])})
        if not found and lines:
            others = [words(x) for x in _lines(src.text)]
            for line, lw in lines:
                vocab = set(lw)
                close = next((o for o in others if len(vocab & set(o)) * 2 >= len(vocab)
                              and SequenceMatcher(None, lw, o, autojunk=False).ratio() >= LINE_RATIO), None)
                if close:
                    found.append({"source": src.label, "kind": "ligne", "excerpt": line[:200]})
                    break
        matches += found
    return {"ok": not matches, "score": round(score, 3), "matches": matches[:10]}
