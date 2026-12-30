# Richmond Squared dealflow

First version, built Dec 29, 2026. Python 3.11 or newer, no dependencies.

## Run it

    python -m unittest discover -s tests     # check the loan arithmetic
    python -m dealflow load                  # labeled set into deals.db
    python -m dealflow eval                  # baseline screen versus Pete's labels
    python -m dealflow cash 1600000 550000   # cash test for one deal

## What is here

| File | What it does |
| --- | --- |
| `config.toml` | Every threshold and assumption in one place |
| `dealflow/finance.py` | Cash to owner test and financing tier |
| `dealflow/screen.py` | Rules-only baseline screen |
| `dealflow/db.py` | SQLite schema: deals, and every decision ever made on them |
| `data/labeled_set_batch1.csv` | 25 deals labeled by Pete, the yardstick |

## Baseline result

The rules-only screen agrees with Pete on 15 of 25 labels (60%). That is the
number a model-based screen has to beat.

## Assumptions to replace

Still marked PLACEHOLDER in `config.toml`: manager salary, the salary assumed
inside EBITDA, and yearly reinvestment. Health insurance is now Pete's own
estimate ($28,000). The loan rate is 10.25%, today's SBA cap on a variable
7(a) loan of this size, chosen by Pete and not yet a lender's quote.
Several labeled deals sit within a few thousand dollars of the income target,
so these numbers change real outcomes.

## Not built yet

- Model-based screen that reads the description and judges fit
- Ingesting deals from the daily inbound sweep
- Drive time lookup, employee count, owner tenure (columns exist, empty)
- Census pipeline for lane 1
- Weekly digest and one-pager output
