# Richmond Squared dealflow

Deal database, cash test and screen for Pete and Sara's acquisition search.

## Where the rules live

The source of truth is two docs in the claude.ai Project "ES 516 ETA":

- `deal-evaluation-criteria.md`: what makes a deal worth pursuing
- `deal-sourcing-machine-plan.md`: the build plan and phases

`config.toml` mirrors the numeric rules. When a rule changes in the docs, change
it here and run `python -m dealflow eval` to see what moved.

## Hard rules

- Never send email or outreach. Draft only. A person sends.
- Never state a company's size or earnings without showing where it came from.
  Listing figures are "as advertised". Estimates are labeled as estimates.
- Missing data stays missing. Do not fill gaps with guesses.
- Anything a person reads (digest, one-pager, sheet) puts the description,
  flags and years in business next to the company name, ahead of the numbers.
- Every deal a person sees carries a link to its source listing. Prefer the
  listing's own page over a search results page. If only a results page is
  known, say so next to the link, and make "find the direct listing link" a
  next action. A deal with no source link at all is not shown as fact.
- CIMs under NDA do not go into prompts until the NDA has been checked.

## How Pete screens

Numbers first, then fit. The cash test is a gate. After it, fit carries most of
the weight. Fit has two parts: learnable (a model can estimate it) and proud to
own (only Pete and Sara judge it, learned from logged examples, never a filter).

## Division of labor (agreed Dec 30, 2026)

- Code scores and ranks: cash test with target and floor, multiple, distance,
  company age, hard rules. Deterministic.
- The model gets the inputs right: it extracts price, earnings and their kind,
  employee count, age and location from messy listings, flags where sources
  disagree, and writes a one-line summary. It does not decide.
- Pete and Sara decide from a short ranked list. Their taste is not predicted.

Why: a model asked to predict Pete's label did not beat the rules-only
baseline on either labeled batch (56% vs 60%, then 48% vs 52%), and the labels
themselves shift with layout and mood. Do not spend effort tuning
`prompts/criteria.md` to raise label agreement.

## The yardsticks

`data/labeled_set_batch1.csv` and `data/labeled_set_batch2.csv` each hold 25
deals labeled by Pete. Do not edit the labels. They are a record of his
decisions and reasons, useful for finding new rules, not a training target.

The yardstick for any model step is extraction accuracy: do the facts it pulls
from a listing match the source when checked by hand.

- `dealflow/extract.py` does the extraction and checks every fact against the
  listing text (the quote must be in the listing, a number must be in its quote).
- Saved listings go in `data/listings/`, which is not committed.
- `data/extraction_key.csv` is the hand-checked key. A person fills it in. Do
  not edit it to make a score look better. It does not exist until Pete has
  checked a first set.
- Two rules Pete set for what counts as the stated figure (Jan 1, 2027): where a
  listing's header field and its description differ by more than 2%, the
  description wins (closer than that, keep the more exact figure);
  and a projected or pro-forma profit figure is never earnings.
- `python -m dealflow eval-extract` scores a draft against the key. An invented
  value (the key is blank, the model gave a number) is the worst kind of miss.

## Working style

Review before editing. Small, incremental changes. Standard library only unless
there is a clear reason to add a dependency.
