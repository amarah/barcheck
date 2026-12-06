import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from barcheck import check_csv
from barcheck.__main__ import main

HEADER = "date,open,high,low,close,volume\n"
GOOD = "2026-09-21,100,103,99,102,1200\n"


class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "prices.csv"

    def check(self, content):
        self.path.write_text(content, encoding="utf-8")
        return check_csv(self.path)

    def codes(self, content):
        return {issue.code for issue in self.check(content).issues}

    def test_valid_file_is_not_modified(self):
        report = self.check(HEADER + GOOD)
        self.assertTrue(report.ok)
        self.assertEqual(report.rows, 1)
        self.assertEqual(self.path.read_text(), HEADER + GOOD)

    def test_headers_ignore_case_whitespace_and_bom(self):
        self.assertTrue(self.check("\ufeff Date ,OPEN,High,low,close,volume\n" + GOOD).ok)

    def test_empty_and_header_only(self):
        self.assertEqual(self.codes(""), {"empty_file"})
        self.assertEqual(self.codes(HEADER), {"no_data"})

    def test_missing_and_duplicate_headers(self):
        self.assertIn("missing_columns", self.codes("date,open\n"))
        self.assertIn("invalid_header", self.codes(HEADER.rstrip() + ",Open\n"))

    def test_bad_row_width(self):
        self.assertEqual(self.codes(HEADER + GOOD.rstrip() + ",extra\n"), {"row_width"})

    def test_nonfinite_and_missing_numbers(self):
        for value in ("NaN", "Infinity", "-Infinity", "sNaN", "", "oops"):
            with self.subTest(value=value):
                self.assertFalse(self.check(HEADER + f"2026-09-21,{value},103,99,102,1\n").ok)

    def test_price_and_volume_bounds(self):
        self.assertIn("nonpositive_price", self.codes(HEADER + "2026-09-21,0,103,0,102,1\n"))
        self.assertIn("negative_volume", self.codes(HEADER + "2026-09-21,100,103,99,102,-1\n"))
        for volume in ("0", "0.5"):
            self.assertTrue(self.check(HEADER + f"2026-09-21,100,103,99,102,{volume}\n").ok)

    def test_impossible_ranges(self):
        for prices in ("104,103,99,102", "100,103,101,102", "100,99,103,102"):
            self.assertIn("invalid_range", self.codes(HEADER + f"2026-09-21,{prices},1\n"))

    def test_flat_bar_is_valid(self):
        self.assertTrue(self.check(HEADER + "2026-09-21,100,100,100,100,1\n").ok)

    def test_dates_are_strict_and_calendar_valid(self):
        for day in ("2026-02-30", "20260921", "2026-09-21T12:00:00", ""):
            self.assertIn("invalid_date", self.codes(HEADER + f"{day},100,103,99,102,1\n"))
        self.assertTrue(self.check(HEADER + "2024-02-29,100,103,99,102,1\n").ok)

    def test_duplicate_and_out_of_order(self):
        self.assertIn("duplicate_bar", self.codes(HEADER + GOOD * 2))
        self.assertIn("out_of_order", self.codes(HEADER + GOOD + GOOD.replace("09-21", "09-20")))

    def test_symbols_have_independent_date_sequences(self):
        content = "symbol," + HEADER + "A," + GOOD + "B," + GOOD
        self.assertTrue(self.check(content).ok)
        self.assertIn("duplicate_bar", self.codes(content + "A," + GOOD))
        self.assertIn("missing_symbol", self.codes("symbol," + HEADER + "," + GOOD))

    def test_quoted_csv_and_extra_columns(self):
        content = HEADER.rstrip() + ",note\n" + GOOD.rstrip() + ',"a,b"\n'
        self.assertTrue(self.check(content).ok)
        self.assertIn("malformed_csv", self.codes(HEADER + '"unterminated'))

    def test_json_and_exit_codes(self):
        for content, expected in ((HEADER + GOOD, 0), (HEADER + GOOD * 2, 1)):
            self.check(content)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main([str(self.path), "--json"]), expected)
            self.assertEqual(json.loads(output.getvalue())["ok"], expected == 0)

    def test_issue_details_can_be_bounded_without_losing_total(self):
        content = HEADER + GOOD * 4
        self.path.write_text(content, encoding="utf-8")
        report = check_csv(self.path, max_issues=2)
        self.assertEqual(report.issue_count, 3)
        self.assertEqual(len(report.issues), 2)
        self.assertTrue(report.issues_truncated)
        self.assertFalse(report.ok)
        self.assertEqual(report.to_dict()["issue_count"], 3)

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([str(self.path), "--max-issues", "1"]), 1)
        self.assertIn("found 3 issues", output.getvalue())
        self.assertIn("Omitted 2 issue details", output.getvalue())

    def test_invalid_issue_limit_is_rejected_by_api(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_csv(self.path, max_issues=value)

    def test_missing_file_and_invalid_encoding(self):
        for exists in (False, True):
            if exists:
                self.path.write_bytes(b"\xff")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main([str(self.path), "--json"]), 2)
            self.assertIn("error", json.loads(output.getvalue()))


if __name__ == "__main__":
    unittest.main()
