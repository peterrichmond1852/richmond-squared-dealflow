"""Command line.

    python -m dealflow load     load the labeled set into deals.db
    python -m dealflow eval     score the baseline screen against Pete's labels
    python -m dealflow cash PRICE EARNINGS [cash_flow|ebitda]
"""

import sys
import tomllib
from collections import Counter
from pathlib import Path

from . import db
from .finance import cash_to_owner
from .screen import baseline_screen

ROOT = Path(__file__).resolve().parent.parent
LABELED = ROOT / "data" / "labeled_set_batch1.csv"


def load_cfg() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def cmd_load() -> None:
    con = db.connect(str(ROOT / "deals.db"))
    n = db.load_labeled_set(con, str(LABELED))
    print(f"Loaded {n} labeled deals into deals.db")


def cmd_eval() -> None:
    cfg = load_cfg()
    rows = db.read_labeled_csv(str(LABELED))
    agree = 0
    confusion = Counter()
    print(f"{'#':>2}  {'label':<13}{'baseline':<13}{'cash to owner':>14}  business")
    for r in rows:
        res = baseline_screen(r, cfg)
        label = r["label_decision"]
        ok = res.decision == label
        agree += ok
        confusion[(label, res.decision)] += 1
        cash = f"{res.cash.owner_cash:>14,.0f}" if res.cash else f"{'':>14}"
        mark = " " if ok else "x"
        print(f"{r['id']:>2}{mark} {label:<13}{res.decision:<13}{cash}  {r['business']}")
        for flag in res.flags:
            print(f"{'':>45}- {flag}")
    print()
    print(f"Agreement with labels: {agree} of {len(rows)} ({agree / len(rows):.0%})")
    pursues = [r for r in rows if r["label_decision"] == "Pursue"]
    caught = sum(baseline_screen(r, cfg).decision != "Pass" for r in pursues)
    print(f"Labeled pursues the baseline did not pass on: {caught} of {len(pursues)}")
    print("Label -> baseline counts:")
    for (label, got), n in sorted(confusion.items()):
        print(f"  {label:<13}-> {got:<13}{n}")


def cmd_cash(args: list) -> None:
    price, earnings = float(args[0]), float(args[1])
    kind = args[2] if len(args) > 2 else "cash_flow"
    c = cash_to_owner(price, earnings, kind, load_cfg())
    print(f"Multiple            {c.multiple:,.2f}x")
    print(f"Loan                {c.loan:,.0f}  (tier {c.tier})")
    print(f"Debt service / yr   {c.debt_service:,.0f}")
    print(f"Cash to owner       {c.owner_cash:,.0f}  ({'passes' if c.passes else 'fails'})")
    print(f"After paying a mgr  {c.owner_cash_after_manager:,.0f}  "
          f"({'passes' if c.passes_with_manager else 'fails'})")


def main() -> None:
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "load":
        cmd_load()
    elif cmd == "eval":
        cmd_eval()
    elif cmd == "cash" and len(args) >= 2:
        cmd_cash(args)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
