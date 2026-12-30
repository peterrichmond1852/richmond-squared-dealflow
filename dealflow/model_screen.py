"""Model-based screen.

Code does the arithmetic. The model reads the description and judges fit.

To keep the measurement honest, the labeled examples shown to the model never
include the deal being judged (leave-one-out). The model is also not told which
lane a deal was filed under, because that was a human judgment about fit.
"""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from .finance import cash_to_owner

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"  # checked against platform.claude.com docs, Dec 29 2026
DEFAULT_MODEL = "claude-sonnet-5-6"

DECISIONS = {"Pursue", "Low priority", "Pass"}
BORDERLINE_BAND = 0.10  # within 10% of the income target counts as borderline

CRITERIA = (Path(__file__).resolve().parent.parent / "prompts" / "criteria.md").read_text(encoding="utf-8")


def _money(x) -> str:
    if x is None:
        return "not stated"
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"


def cash_summary(deal: dict, cfg: dict) -> str:
    """Plain-language result of the cash test, for the prompt."""
    price, earnings = deal.get("asking_price"), deal.get("stated_earnings")
    if price is None or earnings is None:
        return "Cash test: cannot be run, price or earnings missing."
    c = cash_to_owner(price, earnings, deal["earnings_kind"], cfg)
    target = cfg["buyer"]["income_target"]
    gap = (c.owner_cash - target) / target
    if abs(gap) <= BORDERLINE_BAND:
        verdict = "BORDERLINE (within 10% of target, rests on assumed costs)"
    elif gap > 0:
        verdict = "PASSES"
    else:
        verdict = "FAILS"
    return (
        f"Cash test: {verdict}. Cash to owner about {_money(c.owner_cash)} a year against a "
        f"target of {_money(target)}. Multiple {c.multiple:.1f}x. "
        f"After also paying a manager: {_money(c.owner_cash_after_manager)}. "
        f"Financing tier {c.tier} ({'fits SBA 7(a)' if c.tier == 'A' else 'needs more than SBA 7(a)'})."
    )


def deal_facts(deal: dict, cfg: dict) -> str:
    years = deal.get("years_in_business")
    kind = {"cash_flow": "cash flow, likely SDE", "ebitda": "EBITDA", "unknown": "kind unknown"}[deal["earnings_kind"]]
    lines = [
        f"Business: {deal['business']}",
        f"Description and flags: {deal['notes']}",
        f"Years in business: {years if years is not None else 'not stated'}",
        f"Location: {deal['location']} (within radius: {deal['in_radius']})",
        f"Asking price: {_money(deal.get('asking_price'))}",
        f"Stated earnings: {_money(deal.get('stated_earnings'))} ({kind})",
        f"Revenue: {_money(deal.get('revenue'))}",
        cash_summary(deal, cfg),
    ]
    return "\n".join(lines)


def build_prompt(deal: dict, cfg: dict, examples: list) -> str:
    parts = []
    if examples:
        parts.append("Here are deals Pete has already labeled. Learn his taste from them.\n")
        for ex in examples:
            parts.append("<example>")
            parts.append(deal_facts(ex, cfg))
            parts.append(
                f"Pete's decision: {ex['label_decision']}. "
                f"Attraction: {ex['label_attraction'] or 'none'}. "
                f"Concern: {ex['label_concern'] or 'none'}. "
                f"His words: {ex['label_why']}"
            )
            parts.append("</example>\n")
    parts.append("Now screen this deal.\n")
    parts.append("<deal>")
    parts.append(deal_facts(deal, cfg))
    parts.append("</deal>")
    return "\n".join(parts)


def parse_response(text: str) -> dict:
    """Pull the JSON object out of the reply and check it."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    out = json.loads(text[start:end + 1])
    if out.get("decision") not in DECISIONS:
        raise ValueError(f"unexpected decision: {out.get('decision')!r}")
    return out


def call_api(system: str, user: str, model: str) -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("Set the ANTHROPIC_API_KEY environment variable first.")
    body = json.dumps({
        "model": model,
        "max_tokens": 2000,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "x-api-key": key,
        "anthropic-version": API_VERSION,
        "content-type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API error {e.code}: {e.read().decode('utf-8', 'replace')[:500]}") from e
    # A reply can hold several blocks (for example thinking). Keep the text ones.
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def model_screen(deal: dict, cfg: dict, examples: list, model: str = DEFAULT_MODEL, client=None) -> dict:
    reply = (client or call_api)(CRITERIA, build_prompt(deal, cfg, examples), model)
    return parse_response(reply)


def leave_one_out(rows: list, deal: dict) -> list:
    return [r for r in rows if r["id"] != deal["id"]]
