"""Fact extraction.

The model copies facts out of one listing. It does not decide anything. Code
then checks each fact against the listing text:

  - a value must come with a quote that really appears in the listing
  - a number must match a number inside its own quote

A fact that fails a check is kept but flagged, so a person sees it before it
is used. Missing stays missing.

Listing text lives in data/listings/, which is not committed: it is other
people's text, and it keeps anything under NDA out of the repo.
"""

import csv
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from .model_screen import DEFAULT_MODEL, call_api

PROMPT = (Path(__file__).resolve().parent.parent / "prompts" / "extract.md").read_text(encoding="utf-8")

NUMBERS = ("asking_price", "earnings", "revenue", "employee_count",
           "year_established", "years_in_business", "real_estate_value")
CHOICES = {
    "earnings_kind": {"sde", "ebitda", "cash_flow", "net_income", "unknown"},
    "real_estate": {"included", "available", "leased", "not_stated"},
}
FIELDS = ("asking_price", "earnings", "earnings_kind", "revenue", "employee_count",
          "year_established", "years_in_business", "location", "real_estate", "real_estate_value")
MAX_QUOTE_WORDS = 12


class _Text(HTMLParser):
    """Strip tags from a saved web page, skipping scripts and styles."""

    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def read_listing(path) -> str:
    """Text of a saved listing. Accepts plain text or a saved .html page."""
    path = Path(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        p = _Text()
        p.feed(raw)
        raw = " ".join(p.parts)
    return re.sub(r"[ \t\r\f\v]+", " ", raw).strip()


def source_url(path) -> str:
    """Where a saved listing came from, if the file says.

    A text file can carry the link as its first line. A saved web page usually
    names itself in a canonical link tag.
    """
    path = Path(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in (".html", ".htm"):
        m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', raw, re.I)
        return m.group(1) if m else ""
    first = raw.lstrip().splitlines()[0].strip() if raw.strip() else ""
    first = re.sub(r"^(url|source)\s*:\s*", "", first, flags=re.I)
    return first if first.startswith("http") else ""


def _flat(s: str) -> str:
    """Lowercase, straighten quotes, collapse whitespace: for finding a quote in the text."""
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(mm|million|m|thousand|k)?\b", re.I)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6}


def numbers_in(text: str) -> set:
    """Every number written in a piece of text, with K and M expanded."""
    found = set()
    for digits, unit in _NUM.findall(text):
        n = float(digits.replace(",", ""))
        found.add(round(n * _SCALE.get((unit or "").lower(), 1)))
        found.add(round(n))  # "5 m" can also just be 5
    return found


def _as_number(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return round(v)
    got = numbers_in(str(v))
    return max(got) if got else None


def parse_reply(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(text[start:end + 1])


def check(raw: dict, listing_text: str) -> dict:
    """Turn the model's reply into checked facts.

    Returns {"facts": {field: value or None}, "quotes": {field: quote},
             "flags": [plain-language problems], "conflicts": [...], "summary": str}
    """
    haystack = _flat(listing_text)
    facts, quotes, flags = {}, {}, []
    for field in FIELDS:
        cell = raw.get(field) or {}
        if not isinstance(cell, dict):
            cell = {"value": cell, "quote": None}
        value, quote = cell.get("value"), cell.get("quote")
        if field in NUMBERS:
            value = _as_number(value)
        elif isinstance(value, str):
            value = value.strip() or None
        if field in CHOICES and value is not None:
            value = value.lower()
            if value not in CHOICES[field]:
                flags.append(f"{field}: '{value}' is not an allowed answer, dropped")
                value = None
        if field == "real_estate" and value == "not_stated":
            value = None
        if value is None:
            facts[field], quotes[field] = None, None
            continue
        facts[field], quotes[field] = value, quote
        if not quote:
            flags.append(f"{field}: no quote given, cannot be traced to the listing")
        else:
            if _flat(quote) not in haystack:
                flags.append(f"{field}: the quote is not in the listing text")
            elif len(quote.split()) > MAX_QUOTE_WORDS:
                flags.append(f"{field}: quote is longer than {MAX_QUOTE_WORDS} words")
            if field in NUMBERS and value not in numbers_in(quote):
                flags.append(f"{field}: {value:,} does not appear in its own quote")
    conflicts = [str(c) for c in (raw.get("conflicts") or [])]
    return {"facts": facts, "quotes": quotes, "flags": flags,
            "conflicts": conflicts, "summary": (raw.get("summary") or "").strip()}


def extract(listing_text: str, model: str = DEFAULT_MODEL, client=None) -> dict:
    reply = (client or call_api)(PROMPT, f"<listing>\n{listing_text}\n</listing>", model)
    return check(parse_reply(reply), listing_text)


def cash_kind(earnings_kind) -> str:
    """Map the listing's label onto the kinds the cash test knows."""
    if earnings_kind == "ebitda":
        return "ebitda"
    if earnings_kind in ("sde", "cash_flow"):
        return "cash_flow"
    return "unknown"  # the cash test treats unknown as SDE, the conservative reading


# ---- scoring against the hand-checked key ---------------------------------

KEY_COLUMNS = ("file", "source_url") + FIELDS + ("checked_by", "checked_on")


def _norm(field: str, v):
    if v is None or str(v).strip() == "":
        return None
    if field in NUMBERS:
        return _as_number(v)
    return _flat(str(v)).replace(" county", "").rstrip(".")


def read_facts_csv(path) -> dict:
    """{file name: {field: normalized value}} from a draft or a key."""
    with open(path, newline="", encoding="utf-8") as f:
        return {r["file"]: {fld: _norm(fld, r.get(fld)) for fld in FIELDS} for r in csv.DictReader(f)}


def score(draft: dict, key: dict) -> dict:
    """Compare extracted facts with the hand-checked key, field by field.

    Four outcomes per cell:
      right     same value, or both blank
      wrong     both have a value and they differ
      invented  the key is blank but the model gave a value (the worst kind)
      missed    the key has a value and the model left it blank
    """
    per_field = {f: {"right": 0, "wrong": 0, "invented": 0, "missed": 0} for f in FIELDS}
    misses = []
    for name, truth in key.items():
        got = draft.get(name)
        if got is None:
            continue
        for f in FIELDS:
            t, g = truth[f], got[f]
            if t == g:
                kind = "right"
            elif t is None:
                kind = "invented"
            elif g is None:
                kind = "missed"
            else:
                kind = "wrong"
            per_field[f][kind] += 1
            if kind != "right":
                misses.append((name, f, kind, g, t))
    scored = [n for n in key if n in draft]
    return {"per_field": per_field, "misses": misses, "listings": len(scored),
            "not_extracted": [n for n in key if n not in draft]}
