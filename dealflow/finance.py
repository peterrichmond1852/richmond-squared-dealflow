"""The cash to owner test.

One question per deal: after debt service, reinvestment and health insurance,
is there enough left to replace the buyer's income?

Listings quote earnings two ways. SDE ("cash flow") already includes the
owner's pay. True EBITDA is after a market salary for whoever runs the place.
A figure of unknown kind is treated as SDE, which is the cautious reading.
"""

from dataclasses import dataclass


def annual_debt_service(loan: float, rate: float, years: int) -> float:
    """Yearly total of level monthly payments on a fully amortizing loan."""
    if loan <= 0:
        return 0.0
    n = years * 12
    if rate == 0:
        return loan / years
    r = rate / 12
    monthly = loan * r / (1 - (1 + r) ** -n)
    return monthly * 12


@dataclass
class CashTest:
    multiple: float
    loan: float
    debt_service: float
    owner_cash: float
    owner_cash_after_manager: float
    tier: str            # "A": fits under the 7(a) cap. "B": needs something more.
    passes: bool         # owner_cash meets the income target
    passes_with_manager: bool  # still meets it after paying someone to do the owner's job
    band: str = "target"  # target | platform | below_floor
    near_floor: bool = False  # within 10% of the floor either way: rests on assumed costs

    @property
    def clears_floor(self) -> bool:
        return self.band != "below_floor"


def cash_to_owner(price: float, earnings: float, kind: str, cfg: dict) -> CashTest:
    buyer, fin, scr = cfg["buyer"], cfg["financing"], cfg["screen"]

    loan = price * (1 - fin["equity_pct"])
    ds = annual_debt_service(loan, fin["rate"], fin["term_years"])
    capex = earnings * scr["capex_pct"]

    available = earnings
    if kind == "ebitda":
        # EBITDA is after a manager's salary, so the owner can draw that salary too.
        available += buyer["owner_salary_in_ebitda"]

    owner_cash = available - ds - capex - buyer["health_insurance"]
    after_manager = owner_cash - buyer["manager_salary"]

    # Two lines, not one. At or above the target is an income-replacement deal.
    # Between the floor and the target is a platform candidate that has to earn
    # its place on growth potential. Below the floor is a pass.
    target = buyer["income_target"]
    floor = buyer.get("income_floor", target)
    if owner_cash >= target:
        band = "target"
    elif owner_cash >= floor:
        band = "platform"
    else:
        band = "below_floor"

    return CashTest(
        band=band,
        near_floor=abs(owner_cash - floor) <= 0.10 * floor,
        multiple=price / earnings,
        loan=loan,
        debt_service=ds,
        owner_cash=owner_cash,
        owner_cash_after_manager=after_manager,
        tier="A" if loan <= fin["sba_7a_cap"] else "B",
        passes=owner_cash >= buyer["income_target"],
        passes_with_manager=after_manager >= buyer["income_target"],
    )
