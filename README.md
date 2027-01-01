# Richmond Squared dealflow

First version, built Dec 29, 2026. Python 3.11 or newer, no dependencies.

## Run it

    python -m unittest discover -s tests     # check the loan arithmetic
    python -m dealflow load                  # labeled set into deals.db
    python -m dealflow eval                  # baseline screen versus Pete's labels
    python -m dealflow cash 1600000 550000   # cash test for one deal

## Deals that include real estate

    python -m dealflow cash 3800000 527350 --real-estate 2000000

A business loan runs up to 10 years and a real estate loan up to 25. When the
real estate value is known, the cash test uses one loan with a blended term
weighted by each use's share of the price, and also reports the result as two
separate loans. This follows SBA SOP 50 10 8.1, in effect for applications
numbered on or after October 1, 2026, as summarized by one law firm. The older
rule that allowed 25 years on the whole loan when real estate was at least 51%
of the proceeds is gone, so a listing that advertises it may be out of date.
Confirm the structure with a lender. A 504 loan on the real estate is not
modeled.

When a listing mentions real estate but gives no value, the test falls back to
a 10-year loan, says so, and treats the result as a floor.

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

## Pulling facts out of a listing

The model copies facts from a listing. Code checks each one against the text.

1. Save listings into `data/listings/` (create the folder, it is not committed).
   Either save the web page as `.html`, or paste the text into a `.txt` file
   with the listing's link as the first line.
2. `python -m dealflow extract-all` writes `results/extraction-<model>.csv` and
   prints each fact beside the words it came from. Lines marked CHECK failed a
   check. Lines marked CONFLICT are places the listing disagrees with itself.
3. To build the yardstick, copy that file to `data/extraction_key.csv`, check
   every cell against the listing, fix what is wrong, and fill in `checked_by`
   and `checked_on`. Blank means the listing does not say.
4. `python -m dealflow eval-extract` scores a draft against the key. Run
   `extract-all --model claude-haiku-5-5` and score again to compare models.

Checking a copy of the model's draft is quick, but it makes misses easy to
overlook: a blank cell looks correct. Read each listing for facts the draft
left blank.

`data/extraction_key_draft.csv` is a first draft of the key for ten listings,
read from the live pages on Dec 31, 2026. It is not the yardstick until a
person has checked it. Each page was saved into `data/listings` under the name in its `file` column.
Check each row against the page, fill in `checked_by` and `checked_on`, then
save it as `data/extraction_key.csv`. Four listings from the labeled batches
(ids 20, 21, 24, 122) had already been taken down and could not be read.
