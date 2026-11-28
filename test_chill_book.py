import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(REPO_ROOT, "chill_book.py")


def run_cli(db, *args):
    cmd = [sys.executable, CLI, "--db", db] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)


class ChillBookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "store.json")

    def tearDown(self):
        self.tmp.cleanup()

    def load_db(self):
        with open(self.db, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def add_unit(self, name="kitchen-fridge", lo="0", hi="5"):
        result = run_cli(self.db, "add-unit", name, "--min", lo, "--max", hi)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def log(self, unit, temp, at=None):
        args = ["log", unit, temp]
        if at:
            args += ["--at", at]
        result = run_cli(self.db, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_add_unit(self):
        result = self.add_unit()
        self.assertIn("added unit U1", result.stdout)
        data = self.load_db()
        self.assertEqual(data["units"][0]["name"], "kitchen-fridge")
        self.assertEqual(data["units"][0]["min_temp"], "0.0")
        self.assertEqual(data["units"][0]["max_temp"], "5.0")

    def test_add_unit_duplicate_name_rejected(self):
        self.add_unit()
        result = run_cli(self.db, "add-unit", "kitchen-fridge", "--min", "0", "--max", "5")
        self.assertEqual(result.returncode, 2)
        self.assertIn("already exists", result.stderr)

    def test_add_unit_min_must_be_below_max(self):
        result = run_cli(self.db, "add-unit", "broken", "--min", "5", "--max", "5")
        self.assertEqual(result.returncode, 2)
        self.assertIn("min temperature must be below max", result.stderr)
        result = run_cli(self.db, "add-unit", "broken", "--min", "8", "--max", "5")
        self.assertEqual(result.returncode, 2)

    def test_add_unit_bad_temp_rejected(self):
        result = run_cli(self.db, "add-unit", "broken", "--min", "cold", "--max", "5")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid", result.stderr)

    def test_log_in_range(self):
        self.add_unit()
        result = self.log("kitchen-fridge", "3.2", "2026-11-28 09:00")
        self.assertIn("in range", result.stdout)
        self.assertNotIn("OUT OF RANGE", result.stdout)

    def test_log_out_of_range_flagged(self):
        self.add_unit()
        result = self.log("kitchen-fridge", "9.5", "2026-11-28 09:00")
        self.assertIn("OUT OF RANGE", result.stdout)

    def test_log_boundary_values_in_range(self):
        self.add_unit()
        self.assertIn("in range", self.log("U1", "0.0", "2026-11-28 09:00").stdout)
        self.assertIn("in range", self.log("U1", "5.0", "2026-11-28 09:05").stdout)

    def test_log_just_outside_boundary(self):
        self.add_unit()
        self.assertIn("OUT OF RANGE", self.log("U1", "5.1", "2026-11-28 09:00").stdout)
        self.assertIn("OUT OF RANGE", self.log("U1", "-0.1", "2026-11-28 09:05").stdout)

    def test_log_unknown_unit(self):
        result = run_cli(self.db, "log", "no-such-unit", "3.0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown unit", result.stderr)

    def test_log_bad_temp(self):
        self.add_unit()
        result = run_cli(self.db, "log", "U1", "warm")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid", result.stderr)

    def test_log_bad_timestamp(self):
        self.add_unit()
        result = run_cli(self.db, "log", "U1", "3.0", "--at", "28/11/2026 9am")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid timestamp", result.stderr)

    def test_log_accepts_iso_and_space_formats(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28T09:00")
        self.log("U1", "3.1", "2026-11-28 09:05:30")
        self.log("U1", "3.2", "2026-11-28")
        rows = self.load_db()["readings"]
        self.assertEqual(len(rows), 3)

    def test_log_default_timestamp_now(self):
        self.add_unit()
        result = self.log("U1", "3.0")
        self.assertIn("logged T1", result.stdout)
        at = self.load_db()["readings"][0]["at"]
        self.assertRegex(at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_log_lookup_by_id_or_name(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("kitchen-fridge", "3.1", "2026-11-28 10:00")
        self.assertEqual(len(self.load_db()["readings"]), 2)

    def test_status_no_units(self):
        result = run_cli(self.db, "status")
        self.assertEqual(result.returncode, 0)
        self.assertIn("no units yet", result.stdout)

    def test_status_no_readings(self):
        self.add_unit()
        result = run_cli(self.db, "status")
        self.assertIn("no readings", result.stdout)

    def test_status_last_reading_state(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("U1", "8.0", "2026-11-28 10:00")
        result = run_cli(self.db, "status")
        self.assertIn("last 8.0 C at 2026-11-28T10:00:00 (OUT OF RANGE), 2 reading(s)",
                      result.stdout)

    def test_report_no_units(self):
        result = run_cli(self.db, "report")
        self.assertIn("no units yet", result.stdout)

    def test_report_clean_unit_no_breaches(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("U1", "3.5", "2026-11-28 10:00")
        result = run_cli(self.db, "report")
        self.assertIn("0 breach excursion(s)", result.stdout)
        self.assertIn("total breach excursions: 0", result.stdout)

    def test_report_bounded_excursion(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("U1", "6.0", "2026-11-28 09:30")
        self.log("U1", "7.5", "2026-11-28 10:00")
        self.log("U1", "4.0", "2026-11-28 10:30")
        result = run_cli(self.db, "report")
        self.assertIn("1 breach excursion(s)", result.stdout)
        self.assertIn("breach 1: 2026-11-28T09:30:00 -> 2026-11-28T10:30:00 (60 min)",
                      result.stdout)
        self.assertIn("2 reading(s), min 6.0 C, max 7.5 C", result.stdout)

    def test_report_ongoing_excursion(self):
        self.add_unit()
        self.log("U1", "6.0", "2026-11-28 09:30")
        self.log("U1", "7.0", "2026-11-28 10:00")
        result = run_cli(self.db, "report")
        self.assertIn("ongoing (last out-of-range 2026-11-28T10:00:00)", result.stdout)

    def test_report_two_separate_excursions(self):
        self.add_unit()
        self.log("U1", "6.0", "2026-11-28 09:00")
        self.log("U1", "3.0", "2026-11-28 10:00")
        self.log("U1", "7.0", "2026-11-28 11:00")
        self.log("U1", "3.0", "2026-11-28 12:00")
        result = run_cli(self.db, "report")
        self.assertIn("2 breach excursion(s)", result.stdout)
        self.assertIn("breach 1:", result.stdout)
        self.assertIn("breach 2:", result.stdout)

    def test_report_multiple_units_independent(self):
        self.add_unit("fridge-a", "0", "5")
        self.add_unit("freezer-b", "-25", "-15")
        self.log("fridge-a", "8.0", "2026-11-28 09:00")
        self.log("freezer-b", "-20.0", "2026-11-28 09:00")
        result = run_cli(self.db, "report")
        self.assertIn("fridge-a", result.stdout)
        self.assertIn("freezer-b", result.stdout)
        self.assertIn("total breach excursions: 1", result.stdout)

    def test_readings_sorted_by_time_not_insertion(self):
        self.add_unit()
        self.log("U1", "7.0", "2026-11-28 10:00")
        self.log("U1", "3.0", "2026-11-28 09:00")  # earlier, logged later
        result = run_cli(self.db, "status")
        self.assertIn("last 7.0 C", result.stdout)

    def test_same_timestamp_order_is_insertion(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("U1", "9.0", "2026-11-28 09:00")
        result = run_cli(self.db, "status")
        self.assertIn("last 9.0 C", result.stdout)

    def test_export_csv(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        self.log("U1", "8.0", "2026-11-28 10:00")
        out = os.path.join(self.tmp.name, "out.csv")
        result = run_cli(self.db, "export", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(out, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["in_range"], "yes")
        self.assertEqual(rows[1]["in_range"], "no")
        self.assertEqual(rows[0]["unit_name"], "kitchen-fridge")

    def test_persistence_across_invocations(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        result = run_cli(self.db, "status")
        self.assertIn("1 reading(s)", result.stdout)

    def test_store_file_valid_json_no_temp_leftovers(self):
        self.add_unit()
        self.log("U1", "3.0", "2026-11-28 09:00")
        with open(self.db, "r", encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["version"], 1)
        leftovers = [n for n in os.listdir(self.tmp.name) if n.startswith(".chill-book-")]
        self.assertEqual(leftovers, [])

    def test_corrupt_store_rejected(self):
        with open(self.db, "w", encoding="utf-8") as handle:
            handle.write("{nope")
        result = run_cli(self.db, "status")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not valid JSON", result.stderr)

    def test_unsupported_store_version_rejected(self):
        with open(self.db, "w", encoding="utf-8") as handle:
            json.dump({"version": 99}, handle)
        result = run_cli(self.db, "status")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unsupported version", result.stderr)

    def test_freezer_negative_range(self):
        self.add_unit("deep-freezer", "-25", "-15")
        self.assertIn("in range", self.log("deep-freezer", "-18.5", "2026-11-28 09:00").stdout)
        self.assertIn("OUT OF RANGE", self.log("deep-freezer", "-10.0", "2026-11-28 10:00").stdout)

    def test_decimal_precision_no_float_drift(self):
        self.add_unit("case", "2.0", "4.0")
        self.assertIn("in range", self.log("case", "4.04", "2026-11-28 09:00").stdout)
        # 4.04 rounds to one decimal place (4.0) at parse time: still in range.
        self.assertEqual(self.load_db()["readings"][0]["temp"], "4.0")
        self.assertIn("OUT OF RANGE", self.log("case", "4.1", "2026-11-28 10:00").stdout)


if __name__ == "__main__":
    unittest.main()
