"""Command line.

    python -m dealflow load     load the labeled set into deals.db
    python -m dealflow eval     score the baseline screen against Pete's labels
    python -m dealflow cash PRICE EARNINGS [cash_flow|ebitda] [--real-estate VALUE]
    python -m dealflow eval-model [--model ID] [--no-examples] [--data FILE]
                                score the model screen against Pete's labels
                                (needs ANTHROPIC_API_KEY in the environment)
                                --data scores a different labeled file, using
                                all of batch 1 as examples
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


def cmd_eval(args: list = ()) -> None:
    cfg = load_cfg()
    data_path = args[args.index("--data") + 1] if "--data" in args else str(LABELED)
    rows = db.read_labeled_csv(data_path)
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
    re_value = float(args[args.index("--real-estate") + 1]) if "--real-estate" in args else None
    rest = [a for a in args[2:] if a in ("cash_flow", "ebitda", "unknown")]
    kind = rest[0] if rest else "cash_flow"
    c = cash_to_owner(price, earnings, kind, load_cfg(), re_value)
    print(f"Multiple            {c.multiple:,.2f}x on the full price")
    if re_value:
        print(f"Business alone      {price - re_value:,.0f}  ({(price - re_value) / earnings:,.2f}x, before charging it rent)")
        print(f"Real estate         {re_value:,.0f}  ({c.plan.real_estate_share:.1%} of the price)")
    print(f"Loan                {c.loan:,.0f}  (tier {c.tier})")
    if re_value:
        print(f"Structure           {c.plan.structure.replace('_', ' ')}, blended term {c.plan.term_years:.1f} years")
    print(f"Debt service / yr   {c.debt_service:,.0f}")
    band = {"target": "meets the income target",
            "platform": "platform range: clears the floor, short of the target",
            "below_floor": "below the floor"}[c.band]
    near = ", within 10% of the floor" if c.near_floor else ""
    print(f"Cash to owner       {c.owner_cash:,.0f}  ({band}{near})")
    print(f"After paying a mgr  {c.owner_cash_after_manager:,.0f}")
    if re_value:
        print(f"As {c.plan.other_structure.replace('_', ' '):<17}{c.other_owner_cash:,.0f} to owner")


def cmd_eval_model(args: list) -> None:
    import json

    from . import model_screen as ms

    model = args[args.index("--model") + 1] if "--model" in args else ms.DEFAULT_MODEL
    use_examples = "--no-examples" not in args
    data_path = args[args.index("--data") + 1] if "--data" in args else str(LABELED)
    cfg = load_cfg()
    rows = db.read_labeled_csv(data_path)
    # Judging a different file than the yardstick: use the whole yardstick as
    # examples. Judging the yardstick itself: leave the deal being judged out.
    outside = db.read_labeled_csv(str(LABELED)) if "--data" in args else None

    agree = base_agree = 0
    results = []
    how = "none" if not use_examples else ("all of batch 1" if outside else "leave-one-out")
    print(f"Model: {model}   Data: {Path(data_path).name}   Examples: {how}")
    print(f"{'#':>2}  {'label':<13}{'model':<13}{'baseline':<13}business")
    for r in rows:
        if not use_examples:
            examples = []
        else:
            examples = outside if outside else ms.leave_one_out(rows, r)
        out = ms.model_screen(r, cfg, examples, model=model)
        base = baseline_screen(r, cfg).decision
        label = r["label_decision"]
        ok = out["decision"] == label
        agree += ok
        base_agree += base == label
        results.append({"id": r["id"], "business": r["business"], "source_url": r["source_url"],
                        "label": label, "baseline": base, "model": out})
        print(f"{r['id']:>2}{' ' if ok else 'x'} {label:<13}{out['decision']:<13}{base:<13}{r['business']}")
        if not ok:
            print(f"{'':>6}model said: {out.get('why', '')}")
            print(f"{'':>6}Pete said:  {r['label_why']}")

    n = len(rows)
    print()
    print(f"Model agreement:    {agree} of {n} ({agree / n:.0%})")
    print(f"Baseline agreement: {base_agree} of {n} ({base_agree / n:.0%})")
    pursues = [x for x in results if x["label"] == "Pursue"]
    kept = sum(x["model"]["decision"] != "Pass" for x in pursues)
    print(f"Labeled pursues the model did not pass on: {kept} of {len(pursues)}")

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    tag = f"{Path(data_path).stem}-{model}{'' if use_examples else '-noexamples'}"
    path = out_dir / f"eval-{tag}.json"
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Full results saved to {path.relative_to(ROOT)}")


def main() -> None:
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "eval-model":
        try:
            cmd_eval_model(args)
        except RuntimeError as e:
            sys.exit(str(e))
    elif cmd == "load":
        cmd_load()
    elif cmd == "eval":
        cmd_eval(args)
    elif cmd == "cash" and len(args) >= 2:
        cmd_cash(args)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
