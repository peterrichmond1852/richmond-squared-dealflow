import json
import unittest
from pathlib import Path

from dealflow import extract as ex

ROOT = Path(__file__).resolve().parent.parent
TEXT = ex.read_listing(ROOT / "tests" / "fixtures" / "sample_listing.txt")

GOOD = {
    "asking_price": {"value": 1450000, "quote": "Asking Price: $1,450,000"},
    "earnings": {"value": 412500, "quote": "Cash Flow: $412,500"},
    "earnings_kind": {"value": "cash_flow", "quote": "Cash Flow: $412,500"},
    "revenue": {"value": 2100000, "quote": "Gross Revenue: $2.1M"},
    "employee_count": {"value": 14, "quote": "Employees: 14"},
    "year_established": {"value": 1998, "quote": "Established: 1998"},
    "years_in_business": {"value": None, "quote": None},
    "location": {"value": "Dexter, MI", "quote": "Dexter, MI (Washtenaw County)"},
    "real_estate": {"value": "included", "quote": "Real Estate: Included in asking price"},
    "real_estate_value": {"value": None, "quote": None},
    "conflicts": ["Cash flow is $412,500 in the header and $398,000 in the text."],
    "summary": "Makes widgets for regional customers.",
}


def reply(**changes):
    out = json.loads(json.dumps(GOOD))
    out.update(changes)
    return lambda system, user, model: "Here you go:\n" + json.dumps(out)


class Checks(unittest.TestCase):
    def test_clean_reply_has_no_flags(self):
        out = ex.extract(TEXT, client=reply())
        self.assertEqual(out["flags"], [])
        self.assertEqual(out["facts"]["asking_price"], 1450000)
        self.assertEqual(out["facts"]["revenue"], 2100000)
        self.assertEqual(len(out["conflicts"]), 1)

    def test_missing_stays_missing(self):
        out = ex.extract(TEXT, client=reply())
        self.assertIsNone(out["facts"]["years_in_business"])
        self.assertIsNone(out["facts"]["real_estate_value"])

    def test_invented_quote_is_flagged(self):
        out = ex.extract(TEXT, client=reply(
            real_estate_value={"value": 600000, "quote": "Real estate valued at $600,000"}))
        self.assertTrue(any("real_estate_value" in f and "not in the listing" in f for f in out["flags"]))

    def test_number_must_match_its_quote(self):
        out = ex.extract(TEXT, client=reply(
            earnings={"value": 450000, "quote": "Cash Flow: $412,500"}))
        self.assertTrue(any("earnings" in f and "own quote" in f for f in out["flags"]))

    def test_value_without_quote_is_flagged(self):
        out = ex.extract(TEXT, client=reply(employee_count={"value": 14, "quote": None}))
        self.assertTrue(any("employee_count" in f and "no quote" in f for f in out["flags"]))

    def test_bad_choice_is_dropped(self):
        out = ex.extract(TEXT, client=reply(earnings_kind={"value": "profit", "quote": "Cash Flow: $412,500"}))
        self.assertIsNone(out["facts"]["earnings_kind"])

    def test_not_stated_real_estate_is_blank(self):
        out = ex.extract(TEXT, client=reply(real_estate={"value": "not_stated", "quote": None}))
        self.assertIsNone(out["facts"]["real_estate"])
        self.assertEqual(out["flags"], [])

    def test_html_is_stripped(self):
        p = ROOT / "tests" / "fixtures" / "_tmp.html"
        p.write_text("<html><script>var x=1;</script><body><b>Asking Price:</b> $10</body></html>", encoding="utf-8")
        try:
            text = ex.read_listing(p)
        finally:
            p.unlink()
        self.assertIn("Asking Price:", text)
        self.assertNotIn("var x", text)

    def test_numbers_in(self):
        self.assertIn(2100000, ex.numbers_in("Gross Revenue: $2.1M"))
        self.assertIn(527350, ex.numbers_in("Cash Flow: $527,350"))
        self.assertIn(850000, ex.numbers_in("about 850K in sales"))

    def test_cash_kind(self):
        self.assertEqual(ex.cash_kind("ebitda"), "ebitda")
        self.assertEqual(ex.cash_kind("sde"), "cash_flow")
        self.assertEqual(ex.cash_kind("net_income"), "unknown")
        self.assertEqual(ex.cash_kind(None), "unknown")


class Scoring(unittest.TestCase):
    def test_four_outcomes(self):
        blank = {f: None for f in ex.FIELDS}
        key = {"a.txt": {**blank, "asking_price": 100, "earnings": 50, "employee_count": 9}}
        draft = {"a.txt": {**blank, "asking_price": 100, "earnings": 60, "revenue": 500}}
        s = ex.score(draft, key)
        self.assertEqual(s["per_field"]["asking_price"]["right"], 1)
        self.assertEqual(s["per_field"]["earnings"]["wrong"], 1)
        self.assertEqual(s["per_field"]["revenue"]["invented"], 1)
        self.assertEqual(s["per_field"]["employee_count"]["missed"], 1)
        self.assertEqual(len(s["misses"]), 3)

    def test_listing_missing_from_draft_is_reported(self):
        blank = {f: None for f in ex.FIELDS}
        s = ex.score({}, {"a.txt": blank})
        self.assertEqual(s["not_extracted"], ["a.txt"])
        self.assertEqual(s["listings"], 0)


if __name__ == "__main__":
    unittest.main()
