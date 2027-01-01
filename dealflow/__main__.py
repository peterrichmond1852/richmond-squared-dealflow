"""Command line.

    python -m dealflow load     load the labeled set into deals.db
    python -m dealflow eval     score the baseline screen against Pete's labels
    python -m dealflow cash PRICE EARNINGS [cash_flow|ebitda] [--real-estate VALUE]
    python -m dealflow eval-model [--model ID] [--no-examples] [--data FILE]
                                score the model screen against Pete's labels
                                (needs ANTHROPIC_API_KEY in the environment)
                                --data scores a different labeled file, using
                                all of batch 1 as examples
    python -m dealflow extract FILE [--model ID]
                                pull the facts out of one saved listing
    python -m dealflow extract-all [--dir data/listings] [--model ID]
                                do every saved listing, write a draft sheet
    python -m dealflow eval-extract [--draft FILE] [--key FILE]
                                score a draft against the hand-checked key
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


LISTINGS = ROOT / "data" / "listings"
EXTRACTION_KEY = ROOT / "data" / "extraction_key.csv"


def _opt(args: list, name: str, default):
    return args[args.index(name) + 1] if name in args else default


def _print_extraction(name: str, out: dict) -> None:
    print(name)
    print(f"  {out['summary'] or '(no summary)'}")
    for field, value in out["facts"].items():
        shown = "not stated" if value is None else (f"{value:,}" if isinstance(value, int) and "year" not in field else value)
        quote = f'   "{out["quotes"][field]}"' if out["quotes"][field] else ""
        print(f"  {field:<19}{shown}{quote}")
    for c in out["conflicts"]:
        print(f"  CONFLICT  {c}")
    for f in out["flags"]:
        print(f"  CHECK     {f}")


def cmd_extract(args: list) -> None:
    from . import extract as ex

    path = Path(args[0])
    out = ex.extract(ex.read_listing(path), model=_opt(args, "--model", ex.DEFAULT_MODEL))
    _print_extraction(path.name, out)


def cmd_extract_all(args: list) -> None:
    import csv

    from . import extract as ex

    folder = Path(_opt(args, "--dir", str(LISTINGS)))
    model = _opt(args, "--model", ex.DEFAULT_MODEL)
    files = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".txt", ".html", ".htm"))
    if not files:
        sys.exit(f"No .txt or .html listings found in {folder}")
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / f"extraction-{model}.csv"
    flagged = 0
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(list(ex.KEY_COLUMNS) + ["flags", "conflicts", "summary"])
        for p in files:
            out = ex.extract(ex.read_listing(p), model=model)
            _print_extraction(p.name, out)
            print()
            flagged += bool(out["flags"])
            w.writerow([p.name, ex.source_url(p)]
                       + ["" if out["facts"][fld] is None else out["facts"][fld] for fld in ex.FIELDS]
                       + ["", "", " | ".join(out["flags"]), " | ".join(out["conflicts"]), out["summary"]])
    print(f"{len(files)} listings, {flagged} with something to check.")
    print(f"Draft saved to {out_path.relative_to(ROOT)}")
    if not EXTRACTION_KEY.exists():
        print("To make the yardstick: copy that file to data/extraction_key.csv, check every cell")
        print("against the listing, fix what is wrong, and fill in checked_by and checked_on.")


def cmd_eval_extract(args: list) -> None:
    from . import extract as ex

    key_path = Path(_opt(args, "--key", str(EXTRACTION_KEY)))
    if not key_path.exists():
        sys.exit(f"No key at {key_path}. Run extract-all, then hand-check a copy of the draft.")
    draft_arg = _opt(args, "--draft", None)
    if draft_arg:
        draft_path = Path(draft_arg)
    else:
        drafts = sorted((ROOT / "results").glob("extraction-*.csv"), key=lambda p: p.stat().st_mtime)
        if not drafts:
            sys.exit("No draft found in results/. Run extract-all first.")
        draft_path = drafts[-1]
    s = ex.score(ex.read_facts_csv(draft_path), ex.read_facts_csv(key_path))
    print(f"Draft: {draft_path.name}   Key: {key_path.name}   Listings scored: {s['listings']}")
    print(f"{'field':<20}{'right':>6}{'wrong':>7}{'invented':>10}{'missed':>8}")
    total = right = invented = 0
    for field, c in s["per_field"].items():
        print(f"{field:<20}{c['right']:>6}{c['wrong']:>7}{c['invented']:>10}{c['missed']:>8}")
        total += sum(c.values())
        right += c["right"]
        invented += c["invented"]
    if total:
        print(f"\nCells right: {right} of {total} ({right / total:.0%}).  Invented values: {invented}")
    for name, field, kind, got, truth in s["misses"]:
        print(f"  {kind:<9}{name}: {field}  model={got!r}  key={truth!r}")
    if s["not_extracted"]:
        print(f"In the key but not in the draft: {', '.join(s['not_extracted'])}")


def main() -> None:
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "eval-model":
        try:
            cmd_eval_model(args)
        except RuntimeError as e:
            sys.exit(str(e))
    elif cmd in ("extract", "extract-all", "eval-extract") and (cmd != "extract" or args):
        try:
            {"extract": cmd_extract, "extract-all": cmd_extract_all, "eval-extract": cmd_eval_extract}[cmd](args)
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
