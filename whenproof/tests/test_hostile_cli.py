"""Hostile input handling and CLI subprocess behaviour."""

import json
import os
import random
import subprocess
import sys
import unittest

from whenproof import WPError, parse_expression

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_cli(args, timeout=20):
    return subprocess.run(
        [sys.executable, "-m", "whenproof"] + args,
        cwd=ROOT, capture_output=True, text=True, timeout=timeout)


class FuzzTests(unittest.TestCase):
    def test_seeded_malformed_fuzz_no_traceback_no_hang(self):
        rng = random.Random(20261218)
        alphabet = "0123456789*,-/?LW#JANMONSU:. abcdefxyz\t"
        dialects = ["posix", "quartz", "systemd"]
        parsed = rejected = 0
        for _ in range(3000):
            length = rng.randrange(0, 80)
            expr = "".join(rng.choice(alphabet) for _ in range(length))
            dialect = rng.choice(dialects)
            try:
                parse_expression(dialect, expr)
                parsed += 1
            except WPError as error:
                rejected += 1
                self.assertIn(error.exit_code, (2, 3))
                self.assertTrue(error.code)
            # Any other exception type fails the test: zero tracebacks.
        self.assertGreater(rejected, 0)

    def test_seeded_long_input_fuzz_capped(self):
        rng = random.Random(42)
        for _ in range(200):
            expr = "".join(rng.choice("0123456789*,-/ ")
                           for _ in range(rng.randrange(513, 5000)))
            with self.assertRaises(WPError) as caught:
                parse_expression("posix", expr)
            self.assertEqual(caught.exception.code, "expression_too_long")

    def test_huge_number_rejected_without_overflow(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("posix", "9" * 100 + " * * * *")
        self.assertIn(caught.exception.code,
                      ("invalid_value", "value_out_of_range",
                       "field_too_long"))

    def test_many_list_items_capped(self):
        expr = ",".join(["1"] * 200) + " * * * *"
        with self.assertRaises(WPError) as caught:
            parse_expression("posix", expr)
        self.assertIn(caught.exception.code,
                      ("too_many_list_items", "field_too_long",
                       "expression_too_long"))

    def test_control_characters_rejected_with_position(self):
        for bad in ("\x00", "\x07", "\x1b", "\x7f"):
            with self.assertRaises(WPError) as caught:
                parse_expression("posix", "0 0 * * *" + bad)
            self.assertEqual(caught.exception.code, "control_character")
            self.assertEqual(caught.exception.position, 9)


class CliTests(unittest.TestCase):
    def test_cli_parse_human(self):
        result = _run_cli(["parse", "--dialect", "posix", "0 12 * * MON"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("dialect: posix", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_parse_json(self):
        result = _run_cli(["parse", "--dialect", "quartz", "--json",
                           "0 0 12 ? * MON"])
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["schedule"]["dialect"], "quartz")

    def test_cli_next_json_labels_policies(self):
        result = _run_cli([
            "next", "--dialect", "posix", "--tz", "America/New_York",
            "--after", "2026-03-07T00:00:00Z", "--count", "2",
            "--gap", "shift-forward", "--overlap", "both", "--json",
            "30 2 * * *"])
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["gap_policy"], "shift-forward")
        self.assertEqual(payload["overlap_policy"], "both")
        self.assertEqual(payload["occurrences"][1]["kind"],
                         "gap_shift_forward")

    def test_cli_convert_human(self):
        result = _run_cli(["convert", "--from", "posix", "--to", "quartz",
                           "0 12 * * MON"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("quartz: 0 0 12 ? * 2", result.stdout)

    def test_cli_explain(self):
        result = _run_cli(["explain", "--dialect", "posix",
                           "0 0 13 * FRI"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("POSIX OR", result.stdout)

    def test_cli_equiv(self):
        result = _run_cli([
            "equiv", "--a-dialect", "posix", "--a", "0 12 * * MON",
            "--b-dialect", "quartz", "--b", "0 0 12 ? * MON",
            "--days", "90"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("equivalent: yes", result.stdout)

    def test_cli_parse_error_exit_2(self):
        result = _run_cli(["parse", "--dialect", "posix", "99 * * * *"])
        self.assertEqual(result.returncode, 2)
        self.assertIn("value_out_of_range", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_refusal_exit_3(self):
        result = _run_cli(["convert", "--from", "posix", "--to", "quartz",
                           "0 0 13 * FRI"])
        self.assertEqual(result.returncode, 3)
        self.assertIn("posix_dom_dow_or_unrepresentable_in_quartz",
                      result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_usage_exit_4_unknown_command(self):
        result = _run_cli(["frobnicate"])
        self.assertEqual(result.returncode, 4)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_usage_exit_4_missing_option(self):
        result = _run_cli(["parse", "0 12 * * MON"])
        self.assertEqual(result.returncode, 4)

    def test_cli_usage_exit_4_unknown_option(self):
        result = _run_cli(["parse", "--dialect", "posix", "--bogus",
                           "0 12 * * MON"])
        self.assertEqual(result.returncode, 4)

    def test_cli_help_exit_0(self):
        result = _run_cli(["--help"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)

    def test_cli_json_error_shape(self):
        result = _run_cli(["parse", "--dialect", "posix", "--json",
                           "99 * * * *"])
        self.assertEqual(result.returncode, 2)
        payload = json.loads(result.stderr)
        self.assertEqual(payload["error"]["code"], "value_out_of_range")
        self.assertEqual(payload["error"]["field_index"], 0)
        self.assertEqual(payload["error"]["position"], 0)

    def test_cli_non_utf8_argv(self):
        result = subprocess.run(
            [os.fsencode(sys.executable), b"-m", b"whenproof", b"parse",
             b"--dialect", b"posix", b"0 12 * * \xff\xfe"],
            cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"non_utf8_argument", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_cli_malformed_fuzz_subprocess_no_traceback(self):
        rng = random.Random(7)
        alphabet = "0123456789*,-/?LW#:. abc"
        for _ in range(30):
            expr = "".join(rng.choice(alphabet)
                           for _ in range(rng.randrange(0, 40)))
            result = _run_cli(["parse", "--dialect", "quartz", expr],
                              timeout=10)
            self.assertIn(result.returncode, (0, 2, 3, 4))
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
