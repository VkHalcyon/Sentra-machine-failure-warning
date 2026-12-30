"""Unit tests for the SENTRA detection engine. Run: python -m unittest discover tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

BASE = dict(server.MACHINE_DEFS[0][3])  # Induction Motor M-01 baseline
PUMP = dict(server.MACHINE_DEFS[1][3])


def readings(**overrides):
    r = dict(BASE)
    r.update(overrides)
    return r


class TestEngine(unittest.TestCase):
    def test_healthy_is_normal_high_health(self):
        a = server.analyze_readings(readings(), BASE)
        self.assertEqual(a["severity"], "NORMAL")
        self.assertEqual(a["diagnosis"], "normal")
        self.assertGreaterEqual(a["health_score"], 90)

    def test_severe_bearing_wear_is_critical(self):
        a = server.analyze_readings(
            readings(vibration_mm_s=8.4, bearing_temp_c=96, acoustic_db=92,
                     motor_current_a=52, oil_quality_pct=55), BASE)
        self.assertEqual(a["severity"], "CRITICAL")
        self.assertEqual(a["diagnosis"], "bearing_wear")
        self.assertLess(a["health_score"], 45)
        self.assertGreaterEqual(a["confidence"], 0.8)

    def test_overheating_diagnosis(self):
        a = server.analyze_readings(
            readings(bearing_temp_c=94, motor_current_a=54, vibration_mm_s=2.0), BASE)
        self.assertEqual(a["diagnosis"], "overheating")
        self.assertIn(a["severity"], ("WARNING", "CRITICAL"))

    def test_overload_diagnosis(self):
        a = server.analyze_readings(
            readings(motor_current_a=58, load_pct=108, bearing_temp_c=86), BASE)
        self.assertEqual(a["diagnosis"], "overload")

    def test_lubrication_failure_diagnosis(self):
        a = server.analyze_readings(
            readings(oil_quality_pct=28, bearing_temp_c=88, vibration_mm_s=4.8,
                     acoustic_db=84), BASE)
        self.assertEqual(a["diagnosis"], "lubrication_failure")

    def test_misalignment_diagnosis(self):
        a = server.analyze_readings(
            readings(vibration_mm_s=5.6, motor_current_a=50, bearing_temp_c=66), BASE)
        self.assertEqual(a["diagnosis"], "misalignment")

    def test_pressure_anomaly_on_pump(self):
        r = dict(PUMP, pressure_bar=4.2, vibration_mm_s=4.6, acoustic_db=85)
        a = server.analyze_readings(r, PUMP)
        self.assertEqual(a["diagnosis"], "pressure_anomaly")

    def test_iso_vibration_zones(self):
        self.assertEqual(server.vibration_zone(1.5)[0], "good")
        self.assertEqual(server.vibration_zone(3.0)[0], "acceptable")
        self.assertEqual(server.vibration_zone(5.5)[0], "alert")
        self.assertEqual(server.vibration_zone(9.0)[0], "danger")

    def test_evidence_contains_real_numbers(self):
        a = server.analyze_readings(readings(vibration_mm_s=6.25, bearing_temp_c=88), BASE)
        joined = " ".join(a["evidence"])
        self.assertIn("6.25", joined)
        self.assertIn("88", joined)

    def test_rul_healthy_greater_than_degraded(self):
        healthy = server.analyze_readings(readings(), BASE)
        degraded = server.analyze_readings(
            readings(vibration_mm_s=7.8, bearing_temp_c=93, acoustic_db=90), BASE)
        self.assertGreater(healthy["rul_hours"], degraded["rul_hours"])
        self.assertEqual(healthy["rul_hours"], 720)

    def test_validation_rejects_missing_and_bad(self):
        _, err = server.validate_readings({"vibration_mm_s": 1.0})
        self.assertIsNotNone(err)
        bad = readings(vibration_mm_s="fast")
        _, err = server.validate_readings(bad)
        self.assertIsNotNone(err)
        ok, err = server.validate_readings(readings())
        self.assertIsNone(err)
        self.assertEqual(set(ok), set(server.SENSOR_KEYS))

    def test_sensor_status_bands(self):
        self.assertEqual(server.sensor_status(0.0), "NORMAL")
        self.assertEqual(server.sensor_status(0.25), "WATCH")
        self.assertEqual(server.sensor_status(0.5), "WARNING")
        self.assertEqual(server.sensor_status(0.9), "CRITICAL")

    def test_ewma_and_slope(self):
        self.assertAlmostEqual(server.ewma([10, 10, 10]), 10.0)
        self.assertGreater(server.rate_of_change([1, 1, 1, 2, 3, 4, 5, 6, 7]), 0)
        self.assertEqual(server.rate_of_change([1, 2]), 0.0)

    def test_health_never_out_of_range(self):
        extreme = readings(vibration_mm_s=14, bearing_temp_c=125, motor_current_a=120,
                           pressure_bar=0.3, acoustic_db=104, oil_quality_pct=6,
                           load_pct=124, rpm=400)
        a = server.analyze_readings(extreme, BASE)
        self.assertGreaterEqual(a["health_score"], 0)
        self.assertLessEqual(a["health_score"], 100)
        self.assertEqual(a["severity"], "CRITICAL")


if __name__ == "__main__":
    unittest.main()
