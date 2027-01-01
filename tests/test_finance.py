import unittest

from dealflow.finance import annual_debt_service, cash_to_owner

CFG = {
    "buyer": {"income_target": 215000, "health_insurance": 30000,
              "manager_salary": 110000, "owner_salary_in_ebitda": 110000},
    "financing": {"rate": 0.105, "term_years": 10, "equity_pct": 0.10, "sba_7a_cap": 5000000},
    "screen": {"capex_pct": 0.05},
}


class DebtService(unittest.TestCase):
    def test_known_value(self):
        # $100,000 at 12% over 1 year: standard tables give $8,884.88 a month.
        self.assertAlmostEqual(annual_debt_service(100000, 0.12, 1), 8884.88 * 12, delta=0.5)

    def test_zero_rate(self):
        self.assertEqual(annual_debt_service(120000, 0.0, 10), 12000)

    def test_no_loan(self):
        self.assertEqual(annual_debt_service(0, 0.105, 10), 0.0)


class CashToOwner(unittest.TestCase):
    def test_ebitda_beats_sde_at_same_figure(self):
        sde = cash_to_owner(2000000, 500000, "cash_flow", CFG)
        ebitda = cash_to_owner(2000000, 500000, "ebitda", CFG)
        self.assertAlmostEqual(ebitda.owner_cash - sde.owner_cash, 110000)

    def test_500k_sde_at_4x_fails(self):
        # The case discussed in planning: $500k of SDE at 4x does not replace $215k.
        self.assertFalse(cash_to_owner(2000000, 500000, "cash_flow", CFG).passes)

    def test_tier_b_above_cap(self):
        self.assertEqual(cash_to_owner(6000000, 1500000, "ebitda", CFG).tier, "B")
        self.assertEqual(cash_to_owner(5000000, 1500000, "ebitda", CFG).tier, "A")


class RealEstate(unittest.TestCase):
    FIN = CFG["financing"]

    def test_no_real_estate_is_one_ten_year_loan(self):
        from dealflow.finance import loan_plan
        plan = loan_plan(2000000, None, self.FIN)
        self.assertEqual(plan.structure, "single")
        self.assertEqual(plan.term_years, 10)
        self.assertEqual(cash_to_owner(2000000, 500000, "cash_flow", CFG).owner_cash,
                         cash_to_owner(2000000, 500000, "cash_flow", CFG, 0).owner_cash)

    def test_blended_term_matches_the_published_example(self):
        # $5M purchase, $3M real estate: 60% x 25 years + 40% x 10 years = 19 years.
        from dealflow.finance import loan_plan
        plan = loan_plan(5000000, 3000000, self.FIN)
        self.assertEqual(plan.structure, "blended")
        self.assertAlmostEqual(plan.term_years, 19.0)
        self.assertAlmostEqual(plan.real_estate_share, 0.60)

    def test_fabrication_listing(self):
        # $3.8M asking price with $2M of real estate.
        from dealflow.finance import loan_plan
        plan = loan_plan(3800000, 2000000, self.FIN)
        self.assertAlmostEqual(plan.term_years, 17.9, places=1)
        # Two loans cost more per year at the start than one blended loan.
        self.assertGreater(plan.other_debt_service, plan.debt_service)

    def test_real_estate_helps_cash_to_owner(self):
        without = cash_to_owner(3800000, 527350, "cash_flow", CFG)
        with_re = cash_to_owner(3800000, 527350, "cash_flow", CFG, 2000000)
        self.assertGreater(with_re.owner_cash, without.owner_cash)
        self.assertLess(with_re.other_owner_cash, with_re.owner_cash)

    def test_real_estate_cannot_exceed_the_price(self):
        with self.assertRaises(ValueError):
            cash_to_owner(1000000, 300000, "cash_flow", CFG, 1500000)


if __name__ == "__main__":
    unittest.main()
