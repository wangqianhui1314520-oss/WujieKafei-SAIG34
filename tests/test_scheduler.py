import unittest

from helpers import seed_views

import checks
import scheduler


class SchedulerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cafe, cls.views, cls.need, cls.raw = seed_views()
        cls.shifts = scheduler.plan_week(cls.views, cls.cafe, cls.need)
        cls.report = checks.validate(cls.shifts, cls.views, cls.cafe, cls.need)

    def test_all_hard_constraints_pass_independent_check(self):
        self.assertTrue(self.report["allValid"], self.report["problems"][:3])
        for c in self.report["checks"]:
            self.assertEqual(c["ok"], c["total"], c["label"])
            self.assertEqual(c["total"], len(self.shifts))

    def test_every_shift_inside_own_availability(self):
        by = {v["id"]: v for v in self.views}
        for sh in self.shifts:
            windows = by[sh["partner"]]["avail"][sh["day"]]
            self.assertTrue(any(a <= sh["start"] and sh["end"] <= b for a, b in windows), sh)

    def test_deterministic(self):
        again = scheduler.plan_week(self.views, self.cafe, self.need)
        strip = lambda xs: [(x["id"], x["partner"], x["day"], x["station"], x["start"], x["end"]) for x in xs]
        self.assertEqual(strip(again), strip(self.shifts))

    def test_coverage_and_fairness(self):
        self.assertGreaterEqual(self.report["coverage"]["rate"], 0.95)
        lo, hi = self.report["fairRange"]
        self.assertGreaterEqual(lo, 0.5)
        self.assertLessEqual(hi, 1.5)

    def test_untrained_partner_is_never_scheduled(self):
        self.assertFalse([s for s in self.shifts if s["partner"] == "P20"])

    def test_training_unlocks_station_and_improves_coverage(self):
        cafe, views, need, _ = seed_views({"P07": ["barista"]})
        shifts = scheduler.plan_week(views, cafe, need)
        rep = checks.validate(shifts, views, cafe, need)
        self.assertTrue(rep["allValid"])
        self.assertTrue(any(s["partner"] == "P07" and s["station"] == "barista" for s in shifts))
        self.assertGreater(rep["coverage"]["rate"], self.report["coverage"]["rate"])

    def test_gaps_listed_with_explained_candidates(self):
        gaps = self.report["gaps"]
        self.assertTrue(gaps)
        tiers = set()
        for g in gaps:
            for s in scheduler.suggestions(g, self.views, self.shifts, self.cafe, self.need):
                tiers.add(s["tier"])
                self.assertTrue(s["text"])
                if s["tier"] == "training":
                    self.assertIn("培训后可排", s["text"])
        self.assertIn("training", tiers)

    def test_locked_shifts_kept_and_no_new_shift_before_cutoff(self):
        cutoff = 3 * 1440 + 14 * 60  # 周四 14:00
        locked = [dict(s, locked=True) for s in self.shifts if s["day"] * 1440 + s["start"] < cutoff]
        again = scheduler.plan_week(self.views, self.cafe, self.need, locked=locked, cutoff=cutoff)
        kept = {(s["id"], s["partner"], s["start"], s["end"]) for s in again if s.get("locked")}
        self.assertEqual(kept, {(s["id"], s["partner"], s["start"], s["end"]) for s in locked})
        for s in again:
            if not s.get("locked"):
                self.assertGreaterEqual(s["day"] * 1440 + s["start"], cutoff)
        self.assertTrue(checks.validate(again, self.views, self.cafe, self.need)["allValid"])

    def test_explanation_only_uses_real_facts(self):
        sh = self.shifts[0]
        v = next(x for x in self.views if x["id"] == sh["partner"])
        facts = scheduler.explain_facts(sh, v, self.cafe, self.need, self.shifts)
        text = "".join(facts["lines"])
        self.assertIn("可工作时段", text)
        self.assertIn(self.cafe.station_name(sh["station"]), text)


class CheckShiftTest(unittest.TestCase):
    def setUp(self):
        self.cafe, self.views, self.need, _ = seed_views()
        self.v = next(x for x in self.views if x["id"] == "P01")  # 周一 13:00–19:00，可上迎宾和吧台

    def fails(self, shift, others=()):
        return {x["key"] for x in checks.check_shift(shift, self.v, list(others), self.cafe) if not x["ok"]}

    def test_valid(self):
        self.assertEqual(self.fails({"day": 0, "station": "barista", "start": 13 * 60, "end": 16 * 60}), set())

    def test_outside_availability(self):
        self.assertIn("avail", self.fails({"day": 0, "station": "barista", "start": 9 * 60, "end": 11 * 60}))
        self.assertIn("avail", self.fails({"day": 6, "station": "barista", "start": 13 * 60, "end": 15 * 60}))

    def test_untrained(self):
        self.assertIn("trained", self.fails({"day": 0, "station": "deliver", "start": 13 * 60, "end": 15 * 60}))

    def test_length(self):
        self.assertIn("length", self.fails({"day": 0, "station": "greet", "start": 13 * 60, "end": 14 * 60}))
        self.assertIn("length", self.fails({"day": 0, "station": "greet", "start": 13 * 60, "end": 17 * 60}))

    def test_overlap_rest_daily_weekly(self):
        a = {"day": 0, "station": "greet", "start": 13 * 60, "end": 15 * 60}
        self.assertIn("overlap", self.fails({"day": 0, "station": "barista", "start": 14 * 60, "end": 16 * 60}, [a]))
        self.assertIn("rest", self.fails({"day": 0, "station": "barista", "start": 15 * 60, "end": 17 * 60}, [a]))
        b = {"day": 0, "station": "greet", "start": 15 * 60 + 30, "end": 19 * 60}
        self.assertIn("daily", self.fails(b, [a]))
        week = [{"day": d, "station": "barista", "start": 13 * 60, "end": 16 * 60} for d in range(1, 5)] + \
               [{"day": d, "station": "greet", "start": 16 * 60 + 30, "end": 18 * 60 + 30} for d in range(1, 5)] + \
               [{"day": 5, "station": "barista", "start": 10 * 60, "end": 13 * 60}]
        self.assertIn("weekly", self.fails({"day": 0, "station": "barista", "start": 13 * 60, "end": 16 * 60}, week))


if __name__ == "__main__":
    unittest.main()
