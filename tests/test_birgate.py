import datetime
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from birgate.allocate import gate_for, nawba_allocate  # noqa: E402
from birgate.cli import assess  # noqa: E402
from birgate.features import FEATURES, derive  # noqa: E402
from birgate.model import load_model, predict_proba, safety_upper  # noqa: E402


def series(start_depth, slope_m_yr, years=8, step_days=60, seasonal=0.4):
    out = []
    d = datetime.date(2016, 1, 15)
    end = d + datetime.timedelta(days=int(years * 365.25))
    while d <= end:
        t = (d - datetime.date(2016, 1, 15)).days / 365.25
        import math
        depth = start_depth + slope_m_yr * t + seasonal * math.sin(
            2 * math.pi * d.timetuple().tm_yday / 365.25)
        out.append([d.isoformat(), round(depth, 3)])
        d += datetime.timedelta(days=step_days)
    return out


class TestFeatures(unittest.TestCase):
    def test_derive_declining(self):
        feats, extras = derive(series(30, 1.2), critical_m=42.0)
        self.assertEqual(set(feats), set(FEATURES))
        self.assertGreater(feats["slope_3y"], 0.8)
        self.assertLess(extras["days_to_critical"], 3650)
        self.assertGreater(extras["forecast_180_m"], extras["depth_now_m"])

    def test_derive_stable(self):
        feats, extras = derive(series(30, 0.0), critical_m=45.0)
        self.assertAlmostEqual(feats["slope_all"], 0.0, delta=0.15)
        self.assertGreater(feats["margin_m"], 10)

    def test_too_short_raises(self):
        with self.assertRaises(ValueError):
            derive(series(30, 1.0, years=0.5), critical_m=40.0)
        with self.assertRaises(ValueError):
            derive([["2024-01-01", 10.0]] * 3, critical_m=40.0)

    def test_outlier_does_not_tilt_adapted_slope(self):
        clean = series(30, 0.5)
        dirty = [row[:] for row in clean]
        dirty[len(dirty) // 2][1] += 25.0     # one bad tape reading
        _, e_clean = derive(clean, critical_m=50.0)
        _, e_dirty = derive(dirty, critical_m=50.0)
        self.assertAlmostEqual(e_clean["recession_slope_m_yr"],
                               e_dirty["recession_slope_m_yr"], delta=0.35)
        self.assertGreater(
            abs(e_dirty["plain_slope_m_yr"] - e_clean["plain_slope_m_yr"]),
            abs(e_dirty["recession_slope_m_yr"]
                - e_clean["recession_slope_m_yr"]))


class TestModel(unittest.TestCase):
    def test_model_loads_and_predicts(self):
        model = load_model()
        self.assertIn("stumps", model)
        feats, _ = derive(series(30, 1.5), critical_m=41.0)
        p = predict_proba(feats, model)
        self.assertTrue(0.0 < p < 1.0)

    def test_declining_near_critical_scores_higher(self):
        model = load_model()
        f_risk, _ = derive(series(30, 1.5), critical_m=41.5)
        f_safe, _ = derive(series(30, 0.0), critical_m=60.0)
        self.assertGreater(predict_proba(f_risk, model),
                           predict_proba(f_safe, model))

    def test_safety_upper_inflates(self):
        self.assertGreater(safety_upper(0.2), 0.2)
        self.assertLess(safety_upper(0.99), 1.0)


class TestAllocate(unittest.TestCase):
    def wells(self):
        return [
            {"name": "A", "district": "North", "people": 2000, "p_cross": 0.8,
             "days_to_critical": 90, "crew_days": 4, "travel_days": 1,
             "has_alternative": False},
            {"name": "B", "district": "South", "people": 300, "p_cross": 0.7,
             "days_to_critical": 120, "crew_days": 3, "travel_days": 0,
             "has_alternative": False},
            {"name": "C", "district": "North", "people": 5000, "p_cross": 0.05,
             "days_to_critical": 3000, "crew_days": 3, "travel_days": 0,
             "has_alternative": False},
        ]

    def test_gate_thresholds(self):
        self.assertEqual(gate_for(0.9), "ACT_NOW")
        self.assertEqual(gate_for(0.3), "PREPARE")
        self.assertEqual(gate_for(0.15), "WATCH")
        self.assertEqual(gate_for(0.01), "STABLE")

    def test_equity_floor_starts_both_districts_early(self):
        schedule, res = nawba_allocate(self.wells(), crews=1, horizon_days=60)
        started = {s["district"]: s["day"] for s in schedule}
        self.assertIn("North", started)
        self.assertIn("South", started)
        self.assertLessEqual(started["South"], 12)
        by_name = {r["name"]: r for r in res}
        self.assertIsNone(by_name["C"]["done_day"])   # STABLE not scheduled

    def test_alternative_discount_lowers_score(self):
        w = self.wells()
        w[0]["has_alternative"] = True
        _, res_alt = nawba_allocate(w, crews=2, horizon_days=60)
        _, res_plain = nawba_allocate(self.wells(), crews=2, horizon_days=60)
        a = {r["name"]: r for r in res_alt}["A"]["score"]
        b = {r["name"]: r for r in res_plain}["A"]["score"]
        self.assertLess(a, b)

    def test_imminent_job_prioritised(self):
        w = self.wells()
        w[1]["days_to_critical"] = 3000     # B can wait a year
        schedule, _ = nawba_allocate(w, crews=1, horizon_days=60,
                                     equity=False)
        self.assertEqual(schedule[0]["well"], "A")


class TestAssess(unittest.TestCase):
    def test_end_to_end_with_measure_first(self):
        payload = {"crews": 1, "horizon_days": 60, "wells": [
            {"name": "Declining", "district": "North", "people": 1500,
             "critical_depth_m": 41.0, "crew_days": 4, "travel_days": 1,
             "readings": series(30, 1.4)},
            {"name": "Unknown", "district": "South", "people": 800,
             "critical_depth_m": 40.0,
             "readings": [["2024-01-01", 20.0], ["2024-06-01", 21.0]]},
        ]}
        result = assess(payload)
        gates = {w["name"]: w["gate"] for w in result["wells"]}
        self.assertEqual(gates["Unknown"], "MEASURE_FIRST")
        self.assertIn(gates["Declining"],
                      ("ACT_NOW", "PREPARE", "WATCH", "STABLE"))
        json.dumps(result)   # serialisable


if __name__ == "__main__":
    unittest.main()
