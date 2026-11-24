"""Deterministic lookup against a snapshot's dimension records."""

import re
import unicodedata
from difflib import SequenceMatcher

ALIASES = {
    "aluminium": "aluminum", "铝材": "aluminum", "铝": "aluminum",
    "wip": "work in progress", "fg": "finished goods", "成品仓": "finished goods",
    "原料仓": "stores",
}


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"[^\w]+|_", " ", value).strip()
    value = re.sub(r" warehouse$", "", value)
    value = ALIASES.get(value, value)
    return re.sub(r"^lnv test (?:sku )?| ltc$", "", value)


def match(query, options):
    needle = normalize(query)
    if not needle:
        return "missing", []
    ranked = {tier: [] for tier in ("exact", "partial", "suggested")}
    for row in options:
        labels = [normalize(row["value"]), normalize(row["label"])]
        if needle in labels:
            ranked["exact"].append(row)
        elif any(f" {needle} " in f" {label} " for label in labels):
            ranked["partial"].append(row)
        elif len(needle) >= 4 and any(
            SequenceMatcher(None, needle, word).ratio() >= .85
            for label in labels for word in (label, *label.split()) if len(word) >= 4
        ):
            ranked["suggested"].append(row)
    for tier, rows in ranked.items():
        if rows:
            return ("resolved" if len(rows) == 1 and tier != "suggested" else "clarify"), rows[:8]
    return "missing", []
