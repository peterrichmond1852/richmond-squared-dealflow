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
- CIMs under NDA do not go into prompts until the NDA has been checked.

## How Pete screens

Numbers first, then fit. The cash test is a gate. After it, fit carries most of
the weight. Fit has two parts: learnable (a model can estimate it) and proud to
own (only Pete and Sara judge it, learned from logged examples, never a filter).

## The yardstick

`data/labeled_set_batch1.csv` holds 25 deals labeled by Pete on Dec 29, 2026.
Do not edit the labels. Any new screen is measured against them with
`python -m dealflow eval` and must beat the rules-only baseline before it is used.

## Working style

Review before editing. Small, incremental changes. Standard library only unless
there is a clear reason to add a dependency.
