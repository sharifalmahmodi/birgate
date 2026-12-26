import datetime
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from birgate.allocate import (AllocationInputError, gate_for,  # noqa: E402
                              nawba_allocate)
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
        payload = {"crews": 1, "horizon_days": 60, "as_of": "2024-01-20",
                   "wells": [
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


class TestStaleness(unittest.TestCase):
    def test_stale_readings_refused(self):
        rows = series(30, 1.0)  # ends ~2024-01
        last = datetime.date.fromisoformat(rows[-1][0])
        with self.assertRaisesRegex(ValueError, "stale"):
            derive(rows, critical_m=45.0,
                   as_of=last + datetime.timedelta(days=181))

    def test_age_adjusts_days_to_critical(self):
        rows = series(30, 1.2)
        last = datetime.date.fromisoformat(rows[-1][0])
        _, fresh = derive(rows, critical_m=42.0, as_of=last)
        _, aged = derive(rows, critical_m=42.0,
                         as_of=last + datetime.timedelta(days=90))
        self.assertEqual(aged["reading_age_days"], 90)
        self.assertAlmostEqual(fresh["days_to_critical"]
                               - aged["days_to_critical"], 90.0, delta=0.01)

    def test_as_of_truncates_future_readings(self):
        rows = series(30, 1.0)
        mid = datetime.date.fromisoformat(rows[-1][0]) - datetime.timedelta(days=400)
        _, extras = derive(rows, critical_m=45.0, as_of=mid)
        self.assertLessEqual(extras["last_reading"], mid.isoformat())

    def test_assess_stale_well_measure_first(self):
        payload = {"as_of": "2026-12-24", "wells": [{
            "name": "old", "district": "d", "people": 100,
            "critical_depth_m": 45.0, "readings": series(30, 1.0)}]}
        out = assess(payload)
        self.assertEqual(out["wells"][0]["gate"], "MEASURE_FIRST")
        self.assertIn("stale", out["wells"][0]["reason"])


class TestEquityFloorIntegrity(unittest.TestCase):
    def test_prepare_cannot_consume_equity_slot(self):
        wells = [
            {"name": "A-urgent", "district": "A", "people": 100,
             "p_cross": 0.9, "days_to_critical": 30, "crew_days": 10,
             "travel_days": 0},
            {"name": "A-big-prepare", "district": "A", "people": 100000,
             "p_cross": 0.44, "days_to_critical": 30, "crew_days": 1,
             "travel_days": 0},
            {"name": "B-urgent", "district": "B", "people": 100,
             "p_cross": 0.9, "days_to_critical": 30, "crew_days": 10,
             "travel_days": 0},
        ]
        schedule, _ = nawba_allocate(wells, crews=1, horizon_days=60)
        self.assertEqual(schedule[0]["gate"], "ACT_NOW")
        prepare = [s for s in schedule if s["well"] == "A-big-prepare"][0]
        a_urgent = [s for s in schedule if s["well"] == "A-urgent"][0]
        self.assertLess(a_urgent["day"], prepare["day"])

    def test_impossible_inputs_refused(self):
        base = {"name": "X", "district": "A", "people": 100,
                "p_cross": 0.9, "days_to_critical": 30, "crew_days": 3,
                "travel_days": 0}
        for field, value in [("people", -1), ("p_cross", 1.5),
                             ("p_cross", float("nan")), ("crew_days", 0),
                             ("travel_days", -10),
                             ("days_to_critical", -5), ("name", ""),
                             ("district", "")]:
            with self.assertRaises(AllocationInputError):
                nawba_allocate([{**base, field: value}])
        with self.assertRaises(AllocationInputError):
            nawba_allocate([base], crews=0)
        with self.assertRaises(AllocationInputError):
            nawba_allocate([base], horizon_days=-5)

    def test_duplicate_names_across_districts_not_collapsed(self):
        payload = {"crews": 1, "horizon_days": 60, "as_of": "2024-01-20",
                   "wells": [
            {"name": "Bir al-Shamal", "district": "North", "people": 1500,
             "critical_depth_m": 41.0, "crew_days": 4, "travel_days": 1,
             "readings": series(30, 1.4)},
            {"name": "Bir al-Shamal", "district": "South", "people": 800,
             "critical_depth_m": 60.0, "crew_days": 4, "travel_days": 1,
             "readings": series(30, 0.0)},
        ]}
        result = assess(payload)
        self.assertEqual(len(result["wells"]), 2)
        north, south = result["wells"]
        self.assertEqual(north["district"], "North")
        self.assertEqual(south["district"], "South")
        self.assertGreater(north["p_upper"], south["p_upper"])
        self.assertNotEqual(north["gate"], south["gate"])


class TestArtifactContract(unittest.TestCase):
    def test_missing_kappa_refused_by_name(self):
        import copy
        from birgate.model import ModelContractError, load_model, validate_model
        m = copy.deepcopy(load_model()); m.pop("safety_kappa")
        with self.assertRaises(ModelContractError) as ctx:
            validate_model(m)
        self.assertIn("safety_kappa", str(ctx.exception))

    def test_schema_valid_but_wrong_caught_by_checksum(self):
        import copy
        from birgate.model import ModelContractError, load_model, validate_model
        m = copy.deepcopy(load_model()); m["init"] = -20.0
        validate_model(m, check_checksum=False)  # schema alone passes
        with self.assertRaises(ModelContractError) as ctx:
            validate_model(m)
        self.assertIn("sha256", str(ctx.exception))

    def test_features_mismatch_and_sheet_fingerprint(self):
        import copy
        from birgate.model import (ModelContractError, load_model,
                                   model_fingerprint, validate_model)
        from birgate.report import render
        m = copy.deepcopy(load_model())
        m["features"] = list(reversed(m["features"]))
        with self.assertRaises(ModelContractError):
            validate_model(m)
        result = assess({"crews": 1, "horizon_days": 60, "as_of": "2024-01-20",
                         "wells": [{"name": "W", "district": "D", "people": 10,
                                    "critical_depth_m": 41.0, "crew_days": 2,
                                    "travel_days": 0,
                                    "readings": series(30, 1.4)}]})
        sheet = render(result)
        self.assertIn(model_fingerprint(load_model()), sheet)
        self.assertIn("2024-01-20", sheet)


class TestWellInputContract(unittest.TestCase):
    def _payload(self):
        return {"crews": 1, "horizon_days": 60, "as_of": "2024-01-20",
                "wells": [{"name": "W", "district": "D", "people": 100,
                           "critical_depth_m": 41.0, "crew_days": 2,
                           "travel_days": 0, "has_alternative": False,
                           "readings": series(30, 1.4)}]}

    def test_negative_depth_and_false_string_refused_by_name(self):
        from birgate.contracts import WellContractError
        for mutate, field in [
                (lambda p: p["wells"][0]["readings"].__setitem__(
                    -1, [p["wells"][0]["readings"][-1][0], -30.0]), "readings"),
                (lambda p: p["wells"][0].update(has_alternative="false"),
                 "has_alternative"),
                (lambda p: p["wells"][0].pop("district"), "district"),
                (lambda p: p.pop("wells"), "wells")]:
            payload = self._payload(); mutate(payload)
            with self.assertRaises(WellContractError) as ctx:
                assess(payload)
            self.assertIn(field, str(ctx.exception))

    def test_insufficient_history_still_measure_first(self):
        payload = self._payload()
        payload["wells"][0]["readings"] = payload["wells"][0]["readings"][:2]
        result = assess(payload)
        self.assertEqual(result["wells"][0]["gate"], "MEASURE_FIRST")

    def test_cli_bad_input_exit_2_no_sheet(self):
        import tempfile
        from birgate.cli import main
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as fh:
            fh.write("{not json"); path = fh.name
        self.assertEqual(main(["assess", path]), 2)
        self.assertEqual(main(["assess", path + ".missing"]), 2)


if __name__ == "__main__":
    unittest.main()

