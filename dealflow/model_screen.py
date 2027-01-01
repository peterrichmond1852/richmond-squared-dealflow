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
from .screen import mentions_real_estate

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
    c = cash_to_owner(price, earnings, deal["earnings_kind"], cfg, deal.get("real_estate_value"))
    target = cfg["buyer"]["income_target"]
    floor = cfg["buyer"].get("income_floor", target)
    verdict = {
        "target": "MEETS TARGET",
        "platform": "PLATFORM RANGE (clears the floor, short of the target)",
        "below_floor": "BELOW FLOOR",
    }[c.band]
    if c.near_floor:
        verdict += ", CLOSE TO THE FLOOR (within 10%, rests on assumed costs)"
    loan_note = ""
    if c.plan.structure != "single":
        loan_note = (
            f" Real estate is {c.plan.real_estate_share:.0%} of the price, so the loan is tested as "
            f"{c.plan.structure.replace('_', ' ')} (blended term {c.plan.term_years:.1f} years). "
            f"As {c.plan.other_structure.replace('_', ' ')} it would leave about {_money(c.other_owner_cash)}."
        )
    elif mentions_real_estate(deal):
        loan_note = (" The listing includes real estate of unknown value. This was tested as a "
                     "10-year loan, which understates cash to owner. Treat the result as a floor.")
    return (
        f"Cash test: {verdict}. Cash to owner about {_money(c.owner_cash)} a year against a "
        f"target of {_money(target)} and a floor of {_money(floor)}. Multiple {c.multiple:.1f}x. "
        f"After also paying a manager: {_money(c.owner_cash_after_manager)}. "
        f"Financing tier {c.tier} ({'fits SBA 7(a)' if c.tier == 'A' else 'needs more than SBA 7(a)'})."
        f"{loan_note}"
    )


def is_direct_listing(url: str) -> bool:
    """True when the link points at one listing, not a page of search results."""
    results_page_marks = ("-for-sale/", "-for-sale", "/businesses-for-sale", "/listings?", "/city/")
    one_listing_marks = ("/business-opportunity/", "/business-for-sale/", "/business-listing/",
                         "/listings/", "/d/biz-sale/", "/deals/", "/biz/Business-Opportunity/")
    if any(mark in url for mark in one_listing_marks):
        return True
    if url.endswith(".aspx") and "/city/" not in url:
        return True  # single-listing pages on businessesforsale.com and similar
    return not any(mark in url for mark in results_page_marks)


def next_action(deal: dict) -> str:
    """What the machine should do next. Separate from how much attention the deal gets."""
    todo = []
    if deal.get("stated_earnings") is None or deal.get("asking_price") is None:
        todo.append("get price and earnings")
    if not deal.get("real_estate_value") and mentions_real_estate(deal):
        todo.append("get the real estate value (the cash test assumes a 10-year loan without it)")
    if deal.get("drive_minutes") is None and deal.get("in_radius") != "no":
        todo.append("confirm location and drive time")
    if deal.get("years_in_business") is None:
        todo.append("find company age")
    if deal.get("employee_count") is None:
        todo.append("find employee count")
    url = deal.get("source_url") or ""
    if not url:
        todo.append("find the source listing")
    elif not is_direct_listing(url):
        todo.append("find the direct listing link (only a results page is known)")
    return "; ".join(todo)


def apply_hard_rules(deal: dict, out: dict) -> dict:
    """Rules Pete stated outright are enforced in code, not left to the model."""
    out = dict(out)
    if out["decision"] == "Pursue" and deal.get("stated_earnings") is None:
        # Pursue needs numbers. Without stated earnings the ceiling is Low priority.
        out["decision"] = "Low priority"
        out["concern"] = "Missing info"
        out["capped"] = "pursue needs numbers"
    out["next_action"] = next_action(deal)
    return out


def _location(deal: dict) -> str:
    minutes = deal.get("drive_minutes")
    if minutes is not None:
        return f"{deal['location']} (about {minutes} minutes from home)"
    return f"{deal['location']} (within radius: {deal['in_radius']}, drive time not known)"


def deal_facts(deal: dict, cfg: dict) -> str:
    years = deal.get("years_in_business")
    staff = deal.get("employee_count")
    kind = {"cash_flow": "cash flow, likely SDE", "ebitda": "EBITDA", "unknown": "kind unknown"}[deal["earnings_kind"]]
    lines = [
        f"Business: {deal['business']}",
        f"Description and flags: {deal['notes']}",
        f"Years in business: {years if years is not None else 'not stated'}",
        f"Employees: {staff if staff is not None else 'not stated'}",
        f"Location: {_location(deal)}",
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
    return apply_hard_rules(deal, parse_response(reply))


def leave_one_out(rows: list, deal: dict) -> list:
    return [r for r in rows if r["id"] != deal["id"]]
