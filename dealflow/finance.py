"""The cash to owner test.

One question per deal: after debt service, reinvestment and health insurance,
is there enough left to replace the buyer's income?

Listings quote earnings two ways. SDE ("cash flow") already includes the
owner's pay. True EBITDA is after a market salary for whoever runs the place.
A figure of unknown kind is treated as SDE, which is the cautious reading.

Real estate changes the loan. A business loan runs up to 10 years and a real
estate loan up to 25. For SBA 7(a) applications numbered on or after October 1,
2026 (SOP 50 10 8.1), a purchase that includes commercial real estate is
financed as either one loan with a blended term, weighted by each use's share
of the proceeds, or two separate loans. The older rule that put the whole loan
on 25 years when real estate was 51% or more of the proceeds no longer applies.
Source: one law firm's summary of the SOP, read Dec 30 2026. Confirm with a lender.
"""

from dataclasses import dataclass


def annual_debt_service(loan: float, rate: float, years: float) -> float:
    """Yearly total of level monthly payments on a fully amortizing loan."""
    if loan <= 0:
        return 0.0
    n = round(years * 12)
    if rate == 0:
        return loan / years
    r = rate / 12
    monthly = loan * r / (1 - (1 + r) ** -n)
    return monthly * 12


@dataclass
class LoanPlan:
    structure: str          # single | blended | two_loans
    term_years: float       # the one term, or the blended term
    debt_service: float     # yearly, in the first years of the loan
    real_estate_share: float = 0.0
    # The structure not chosen, for comparison. None when there is no real estate.
    other_structure: str = ""
    other_debt_service: float = None


def loan_plan(price: float, real_estate_value, fin: dict) -> LoanPlan:
    loan = price * (1 - fin["equity_pct"])
    rate, biz_term = fin["rate"], fin["term_years"]

    if not real_estate_value:
        return LoanPlan("single", biz_term, annual_debt_service(loan, rate, biz_term))
    if real_estate_value < 0 or real_estate_value > price:
        raise ValueError("real estate value must be between 0 and the asking price")

    re_term = fin.get("real_estate_term_years", 25)
    share = real_estate_value / price
    blended_term = share * re_term + (1 - share) * biz_term
    blended = annual_debt_service(loan, rate, blended_term)
    two = (annual_debt_service(loan * share, rate, re_term)
           + annual_debt_service(loan * (1 - share), rate, biz_term))

    if fin.get("real_estate_structure", "blended") == "two_loans":
        return LoanPlan("two_loans", blended_term, two, share, "blended", blended)
    return LoanPlan("blended", blended_term, blended, share, "two_loans", two)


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
    plan: LoanPlan = None
    other_owner_cash: float = None  # cash to owner under the structure not chosen

    @property
    def clears_floor(self) -> bool:
        return self.band != "below_floor"


def cash_to_owner(price: float, earnings: float, kind: str, cfg: dict,
                  real_estate_value=None) -> CashTest:
    buyer, fin, scr = cfg["buyer"], cfg["financing"], cfg["screen"]

    loan = price * (1 - fin["equity_pct"])
    plan = loan_plan(price, real_estate_value, fin)
    ds = plan.debt_service
    capex = earnings * scr["capex_pct"]

    available = earnings
    if kind == "ebitda":
        # EBITDA is after a manager's salary, so the owner can draw that salary too.
        available += buyer["owner_salary_in_ebitda"]

    before_debt = available - capex - buyer["health_insurance"]
    owner_cash = before_debt - ds
    after_manager = owner_cash - buyer["manager_salary"]
    other = None if plan.other_debt_service is None else before_debt - plan.other_debt_service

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
        plan=plan,
        other_owner_cash=other,
    )
