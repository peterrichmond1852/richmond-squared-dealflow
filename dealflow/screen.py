"""Baseline screen: rules only, no model.

This exists to be beaten. It applies the hard rules from the criteria doc in
the order Pete actually screens: numbers first, then fit. It cannot judge fit
from a description, which is the job of the model-based screen that comes next.
Its score against the labeled set is the bar that screen has to clear.
"""

from dataclasses import dataclass, field

from .finance import cash_to_owner


@dataclass
class Result:
    decision: str                 # Pursue | Low priority | Pass
    concern: str = ""             # main thing holding it back
    flags: list = field(default_factory=list)
    cash: object = None


def mentions_real_estate(deal: dict) -> bool:
    text = f"{deal.get('business', '')} {deal.get('notes', '')}".lower()
    return any(p in text for p in ("real estate", "with property", "acre", "building included"))


def baseline_screen(deal: dict, cfg: dict) -> Result:
    scr = cfg["screen"]
    text = f"{deal['business']} {deal['notes']}".lower()
    lane = deal.get("lane")
    flags = []

    years = deal.get("years_in_business")
    if years is None:
        flags.append("company age unknown")
    elif years < scr["min_years"]:
        flags.append(f"under {scr['min_years']} years old")

    if deal["in_radius"] == "no":
        return Result("Pass", "Distance", flags)

    for word in scr["skip_industries"]:
        if word in text:
            return Result("Pass", "Industry", flags)
    for word in scr["skip_keywords"]:
        if word in text:
            return Result("Pass", "Fit", flags)

    price, earnings = deal.get("asking_price"), deal.get("stated_earnings")
    if price is None or earnings is None:
        # Three-tier rule. Rules cannot see "obvious fit", so the best they can
        # do is: interesting lane means low priority, anything else is a pass.
        if lane in (1, 2):
            return Result("Low priority", "Missing info", flags)
        return Result("Pass", "Missing info", flags)

    re_value = deal.get("real_estate_value")
    cash = cash_to_owner(price, earnings, deal["earnings_kind"], cfg, re_value)
    if re_value:
        flags.append(f"real estate is {cash.plan.real_estate_share:.0%} of the price: "
                     f"{cash.plan.structure.replace('_', ' ')} term, {cash.plan.term_years:.1f} years blended")
    elif mentions_real_estate(deal):
        flags.append("includes real estate of unknown value: tested as a 10-year loan, "
                     "which is too harsh. Get the real estate value")
    if cash.tier == "B":
        flags.append("tier B: needs 504, seller note or equity beyond 7(a)")
    if cash.multiple <= scr["low_multiple_warning"]:
        flags.append("very low multiple: check whether the owner is the business")
    if not cash.passes_with_manager:
        flags.append("fails cash test once a manager is paid: may be a job, not a business")

    if cash.near_floor:
        flags.append("within 10% of the income floor: outcome rests on assumed costs")
    if not cash.clears_floor:
        return Result("Pass", "Size", flags, cash)
    if cash.multiple > scr["max_multiple"]:
        return Result("Pass", "Price", flags, cash)
    if cash.band == "platform":
        # Rules cannot judge a growth case, so the most they can say is "look".
        flags.append("platform range: below income target, needs a growth case")
        return Result("Low priority", "Size", flags, cash)
    if lane in (1, 2):
        return Result("Pursue", "", flags, cash)
    return Result("Low priority", "", flags, cash)
