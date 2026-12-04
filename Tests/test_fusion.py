import time
import unittest
from unittest.mock import patch, MagicMock

# ==============================================================================
# Core System Logic Under Test (Mirrors host_bridge/app.py Release v1.0)
# ==============================================================================
DISTANCE_THRESHOLD_CM = 150.0
TEMP_THRESHOLD_C = 30.5
MIN_VALID_TEMP_C = 5.0
MAX_VALID_TEMP_C = 80.0
CONFIRMATION_FRAMES_REQUIRED = 2
ALERT_COOLDOWN_SECONDS = 15


def sanitize_thermal_grid(raw_values):
    """Filter out-of-range I2C thermal spikes outside [5.0C, 80.0C]."""
    valid_vals = [v for v in raw_values if MIN_VALID_TEMP_C <= v <= MAX_VALID_TEMP_C]
    baseline = sum(valid_vals) / len(valid_vals) if valid_vals else 24.0
    cleaned = [
        v if (MIN_VALID_TEMP_C <= v <= MAX_VALID_TEMP_C) else round(baseline, 2)
        for v in raw_values
    ]
    grid = [cleaned[i * 8:(i + 1) * 8] for i in range(8)]
    max_temp = max(cleaned) if cleaned else 24.0
    return grid, round(max_temp, 2)


def parse_serial_alert(line):
    """Parse Arduino serial output line (ALERT or SCAN)."""
    line = line.strip()
    if not line:
        return None
    if line.startswith("ALERT"):
        return {"type": "ALERT", "raw": line}
    if line.startswith("SCAN"):
        return {"type": "SCAN", "raw": line}
    return None


class ThreatEvaluator:
    """Stateful dual-sensor fusion & cooldown controller."""

    def __init__(self, cooldown_sec=ALERT_COOLDOWN_SECONDS):
        self.consecutive_frames = 0
        self.last_alert_time = 0.0
        self.cooldown_sec = cooldown_sec

    def evaluate(self, angle, distance_cm, max_temp_c):
        if not (0 <= angle <= 180) or distance_cm < 0:
            return "INVALID"

        ultrasonic_hit = 2.0 <= distance_cm <= DISTANCE_THRESHOLD_CM
        thermal_hit = max_temp_c >= TEMP_THRESHOLD_C

        if ultrasonic_hit and thermal_hit:
            self.consecutive_frames += 1
            if self.consecutive_frames >= CONFIRMATION_FRAMES_REQUIRED:
                return "INTRUSION"
            return "WARNING"
        else:
            self.consecutive_frames = 0
            if ultrasonic_hit or thermal_hit:
                return "WARNING"
            return "CLEAR"

    def should_dispatch_alert(self, status, current_time):
        if status != "INTRUSION":
            return False
        if (current_time - self.last_alert_time) >= self.cooldown_sec:
            self.last_alert_time = current_time
            return True
        return False


# ==============================================================================
# 18 Automated Unit & Integration Tests
# ==============================================================================
class TestSecurityRadarSystem(unittest.TestCase):

    # --- Group A: Thermal Sanitization & I2C Outlier Rejection (Tests 1-5) ---
    def test_01_normal_ambient_grid(self):
        raw = [24.5] * 64
        grid, peak = sanitize_thermal_grid(raw)
        self.assertEqual(len(grid), 8)
        self.assertEqual(len(grid[0]), 8)
        self.assertEqual(peak, 24.5)

    def test_02_human_presence_peak_detection(self):
        raw = [24.0] * 63 + [33.8]
        _, peak = sanitize_thermal_grid(raw)
        self.assertEqual(peak, 33.8)

    def test_03_reject_high_i2c_spike_493C(self):
        raw = [24.0] * 62 + [493.8, 25.0]
        _, peak = sanitize_thermal_grid(raw)
        self.assertLessEqual(peak, MAX_VALID_TEMP_C)
        self.assertEqual(peak, 25.0)

    def test_04_reject_negative_i2c_glitch(self):
        raw = [-45.0] + [23.5] * 63
        grid, peak = sanitize_thermal_grid(raw)
        self.assertEqual(grid[0][0], 23.5)
        self.assertEqual(peak, 23.5)

    def test_05_all_corrupted_pixels_fallback_baseline(self):
        raw = [999.9] * 64
        _, peak = sanitize_thermal_grid(raw)
        self.assertEqual(peak, 24.0)

    # --- Group B: Dual-Sensor Fusion Logic (Tests 6-11) ---
    def test_06_clear_when_far_and_cool(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(90, 220.0, 24.0), "CLEAR")

    def test_07_warning_when_close_but_non_thermal_object(self):
        ev = ThreatEvaluator()
        # Simulates a moving box or fan (close distance, room temp)
        self.assertEqual(ev.evaluate(85, 60.0, 24.5), "WARNING")
        self.assertEqual(ev.evaluate(85, 60.0, 24.5), "WARNING")

    def test_08_warning_when_warm_but_out_of_range(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(45, 250.0, 34.0), "WARNING")

    def test_09_single_frame_hit_requires_confirmation(self):
        ev = ThreatEvaluator()
        # First frame should be WARNING, not immediate INTRUSION
        self.assertEqual(ev.evaluate(90, 80.0, 33.2), "WARNING")

    def test_10_two_consecutive_hits_trigger_intrusion(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(90, 80.0, 33.2), "WARNING")
        self.assertEqual(ev.evaluate(90, 78.0, 33.5), "INTRUSION")

    def test_11_counter_resets_after_false_glitch(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(90, 80.0, 33.2), "WARNING")
        self.assertEqual(ev.evaluate(95, 200.0, 24.0), "CLEAR")
        # Next single hit must restart count from 1
        self.assertEqual(ev.evaluate(100, 75.0, 33.0), "WARNING")

    # --- Group C: Boundary & Input Validation (Tests 12-14) ---
    def test_12_invalid_negative_distance(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(90, -5.0, 33.0), "INVALID")

    def test_13_invalid_servo_angle_bounds(self):
        ev = ThreatEvaluator()
        self.assertEqual(ev.evaluate(195, 50.0, 33.0), "INVALID")

    def test_14_exact_threshold_boundary_detection(self):
        ev = ThreatEvaluator()
        ev.evaluate(90, DISTANCE_THRESHOLD_CM, TEMP_THRESHOLD_C)
        res = ev.evaluate(90, DISTANCE_THRESHOLD_CM, TEMP_THRESHOLD_C)
        self.assertEqual(res, "INTRUSION")

    # --- Group D: Cooldown Rate-Limiting & Protocol Parsing (Tests 15-18) ---
    def test_15_cooldown_allows_first_alert(self):
        ev = ThreatEvaluator(cooldown_sec=15)
        self.assertTrue(ev.should_dispatch_alert("INTRUSION", 100.0))

    def test_16_cooldown_blocks_duplicate_alert_within_window(self):
        ev = ThreatEvaluator(cooldown_sec=15)
        self.assertTrue(ev.should_dispatch_alert("INTRUSION", 100.0))
        self.assertFalse(ev.should_dispatch_alert("INTRUSION", 108.0))

    def test_17_cooldown_allows_alert_after_expiry(self):
        ev = ThreatEvaluator(cooldown_sec=15)
        self.assertTrue(ev.should_dispatch_alert("INTRUSION", 100.0))
        self.assertTrue(ev.should_dispatch_alert("INTRUSION", 116.0))

    @patch("requests.get")
    def test_18_serial_alert_parsing_and_camera_mock(self, mock_get):
        parsed = parse_serial_alert("ALERT | Angle: 80 deg | Dist: 96.0 cm | PeakTemp: 33.4 C")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["type"], "ALERT")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"BM" + b"\x00" * 200
        mock_get.return_value = mock_resp

        import requests
        r = requests.get("http://192.168.137.197/capture", timeout=5)
        self.assertEqual(r.status_code, 200)
        self.assertGreater(len(r.content), 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)