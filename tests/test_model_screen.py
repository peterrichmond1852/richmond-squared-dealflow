import tomllib
import unittest
from pathlib import Path

from dealflow import db
from dealflow.model_screen import (
    build_prompt, cash_summary, leave_one_out, model_screen, parse_response,
)

ROOT = Path(__file__).resolve().parent.parent
with open(ROOT / "config.toml", "rb") as f:
    CFG = tomllib.load(f)
ROWS = db.read_labeled_csv(str(ROOT / "data" / "labeled_set_batch1.csv"))


class Leakage(unittest.TestCase):
    """The deal being judged must never appear among the labeled examples."""

    def test_held_out_deal_is_not_an_example(self):
        for deal in ROWS:
            examples = leave_one_out(ROWS, deal)
            self.assertEqual(len(examples), len(ROWS) - 1)
            self.assertNotIn(deal["id"], [e["id"] for e in examples])

    def test_prompt_never_shows_the_held_out_label(self):
        for deal in ROWS:
            prompt = build_prompt(deal, CFG, leave_one_out(ROWS, deal))
            target = prompt.split("<deal>")[1]
            self.assertNotIn("Pete's decision", target)
            self.assertNotIn("His words", target)
            # Exactly one "decision" line per example, none for the held-out deal.
            self.assertEqual(prompt.count("Pete's decision:"), len(ROWS) - 1)

    def test_lane_is_not_shown(self):
        prompt = build_prompt(ROWS[0], CFG, leave_one_out(ROWS, ROWS[0]))
        self.assertNotIn("lane", prompt.lower())


class CashSummary(unittest.TestCase):
    def test_missing_numbers(self):
        deal = next(r for r in ROWS if r["asking_price"] is None)
        self.assertIn("cannot be run", cash_summary(deal, CFG))

    def test_annuity_agency_is_in_the_platform_range(self):
        # About $211k to owner: under the $215k target, well over the $125k floor.
        agency = next(r for r in ROWS if r["business"] == "Annuity insurance agency")
        self.assertIn("PLATFORM RANGE", cash_summary(agency, CFG))

    def test_below_floor_is_named(self):
        supplier = next(r for r in ROWS if r["business"].startswith("Surface prep"))
        self.assertIn("BELOW FLOOR", cash_summary(supplier, CFG))


class Parsing(unittest.TestCase):
    def test_json_with_text_around_it(self):
        out = parse_response('Sure.\n{"decision": "Pass", "concern": "Industry", "why": "x"}\nDone')
        self.assertEqual(out["decision"], "Pass")

    def test_bad_decision_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_response('{"decision": "Maybe"}')

    def test_no_json_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_response("I think this is a pass.")


class HardRules(unittest.TestCase):
    PURSUE = '{"decision": "Pursue", "attraction": "Fit", "concern": "", "learnable": "high", "why": "x"}'

    def test_pursue_is_capped_without_earnings(self):
        deal = next(r for r in ROWS if r["stated_earnings"] is None)
        out = model_screen(deal, CFG, [], client=lambda s, u, m: self.PURSUE)
        self.assertEqual(out["decision"], "Low priority")
        self.assertEqual(out["concern"], "Missing info")
        self.assertIn("get price and earnings", out["next_action"])

    def test_pursue_stands_with_earnings(self):
        deal = next(r for r in ROWS if r["stated_earnings"] is not None)
        out = model_screen(deal, CFG, [], client=lambda s, u, m: self.PURSUE)
        self.assertEqual(out["decision"], "Pursue")

    def test_drive_time_is_shown_when_known(self):
        deal = dict(ROWS[3], drive_minutes=58)
        self.assertIn("about 58 minutes from home", build_prompt(deal, CFG, []))


class SourceLinks(unittest.TestCase):
    def test_every_labeled_deal_has_a_source_link(self):
        batch2 = db.read_labeled_csv(str(ROOT / "data" / "labeled_set_batch2.csv"))
        for deal in ROWS + batch2:
            self.assertTrue(deal["source_url"].startswith("https://"), deal["business"])

    def test_results_pages_are_told_apart_from_listings(self):
        from dealflow.model_screen import is_direct_listing, next_action
        listing = "https://www.bizbuysell.com/business-opportunity/hardwood-steam-bending-company/2564766/"
        results = "https://www.bizbuysell.com/michigan/building-and-construction-businesses-for-sale/"
        self.assertTrue(is_direct_listing(listing))
        self.assertFalse(is_direct_listing(results))
        deal = dict(ROWS[0], source_url=results)
        self.assertIn("find the direct listing link", next_action(deal))


class FakeClient(unittest.TestCase):
    def test_end_to_end_with_fake_model(self):
        seen = {}

        def fake(system, user, model):
            seen["system"], seen["user"], seen["model"] = system, user, model
            return '{"decision": "Low priority", "attraction": "Size", "concern": "Industry", "learnable": "medium", "why": "ok"}'

        out = model_screen(ROWS[0], CFG, leave_one_out(ROWS, ROWS[0]), client=fake)
        self.assertEqual(out["decision"], "Low priority")
        self.assertIn("Numbers come first", seen["system"])
        self.assertIn(ROWS[0]["business"], seen["user"])


if __name__ == "__main__":
    unittest.main()
