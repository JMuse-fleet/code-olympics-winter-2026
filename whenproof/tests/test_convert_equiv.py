"""Conversion exactness (round-trip occurrence sets) and refusals."""

import unittest
from datetime import datetime, timezone

from whenproof import WPError, convert, equivalence, parse_expression

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _add_table(cls, prefix, cases, check):
    for index, case in enumerate(cases):
        def make(case=case):
            def test(self):
                check(self, case)
            return test
        setattr(cls, "%s_%02d" % (prefix, index), make())


class ExactConversionTests(unittest.TestCase):
    pass


# (from_dialect, expression, to_dialect, expected converted string)
EXACT = [
    ("posix", "0 12 * * MON", "quartz", "0 0 12 ? * 2"),
    ("posix", "0 12 15 * *", "quartz", "0 0 12 15 * ?"),
    ("posix", "0 12 * * *", "quartz", "0 0 12 * * ?"),
    ("posix", "30 4 1,15 * *", "quartz", "0 30 4 1,15 * ?"),
    ("posix", "0 12 * * MON", "systemd", "Mon *-*-* 12:00:00"),
    ("posix", "0 12 15 * *", "systemd", "*-*-15 12:00:00"),
    ("posix", "*/15 9-17 * * MON-FRI", "systemd",
     "Mon,Tue,Wed,Thu,Fri *-*-* 09..17:00,15,30,45:00"),
    ("quartz", "0 0 12 ? * MON", "posix", "0 12 * * 1"),
    ("quartz", "0 0 12 15 * ?", "posix", "0 12 15 * *"),
    ("quartz", "0 0 12 * * ?", "posix", "0 12 * * *"),
    ("quartz", "0 30 4 1,15 * ?", "systemd", "*-*-01,15 04:30:00"),
    ("quartz", "30 0 12 * * ?", "systemd", "*-*-* 12:00:30"),
    ("quartz", "0 0 12 1 1 ? 2028", "systemd", "2028-01-01 12:00:00"),
    ("systemd", "Mon *-*-* 12:00:00", "posix", "0 12 * * 1"),
    ("systemd", "*-*-15 12:00:00", "posix", "0 12 15 * *"),
    ("systemd", "daily", "posix", "0 0 * * *"),
    ("systemd", "weekly", "quartz", "0 0 0 ? * 2"),
    ("systemd", "Mon..Fri *-*-* 09:30:00", "quartz", "0 30 9 ? * 2-6"),
    ("posix", "0 0 1-31 * MON", "quartz", "0 0 0 * * ?"),
    ("posix", "0 0 13 * 0-6", "systemd", "*-*-* 00:00:00"),
    ("systemd", "Mon *-*-01..31 00:00:00", "posix", "0 0 * * 1"),
    ("posix", "0 0 */2 * MON", "posix", "0 0 */2 * 1"),
    ("posix", "0 0 1-31 * MON", "posix", "0 0 1-31 * 1"),
    ("quartz", "0 0 12 L * ?", "quartz", "0 0 12 L * ?"),
    ("quartz", "0 0 12 ? * 6#3", "quartz", "0 0 12 ? * FRI#3"),
    ("systemd", "Mon *-*-01 00:00:00", "systemd",
     "Mon *-*-01 00:00:00"),
]


def _check_exact(test, case):
    source, expr, target, expected = case
    schedule = parse_expression(source, expr)
    converted = convert(schedule, target)
    test.assertEqual(converted, expected)
    # Round-trip: occurrence sets must match over a horizon that
    # includes DST transitions in America/New_York.
    converted_schedule = parse_expression(target, converted)
    result = equivalence(schedule, converted_schedule,
                         "America/New_York", START, 400)
    test.assertTrue(result["equivalent"], result)


_add_table(ExactConversionTests, "test_exact", EXACT, _check_exact)


class RefusalTests(unittest.TestCase):
    pass


# (from_dialect, expression, to_dialect, expected refusal code)
REFUSALS = [
    ("posix", "0 0 13 * FRI", "quartz",
     "posix_dom_dow_or_unrepresentable_in_quartz"),
    ("posix", "0 0 13 * FRI", "systemd",
     "posix_dom_dow_or_unrepresentable_in_systemd"),
    ("posix", "0 0 */2 * MON", "quartz",
     "posix_star_step_and_dom_dow_unrepresentable_in_quartz"),
    ("posix", "0 0 */2 * MON", "systemd",
     "posix_star_step_and_dom_dow_unrepresentable_in_systemd"),
    ("quartz", "30 0 12 * * ?", "posix",
     "seconds_unrepresentable_in_posix"),
    ("quartz", "0 0 12 * * ? 2028", "posix",
     "year_unrepresentable_in_posix"),
    ("quartz", "0 0 12 L * ?", "posix",
     "last_day_of_month_L_unrepresentable_in_posix"),
    ("quartz", "0 0 12 L-2 * ?", "posix",
     "last_day_offset_L_minus_n_unrepresentable_in_posix"),
    ("quartz", "0 0 12 LW * ?", "systemd",
     "last_weekday_LW_unrepresentable_in_systemd"),
    ("quartz", "0 0 12 15W * ?", "posix",
     "nearest_weekday_nW_unrepresentable_in_posix"),
    ("quartz", "0 0 12 ? * 6L", "systemd",
     "last_weekday_of_month_xL_unrepresentable_in_systemd"),
    ("quartz", "0 0 12 ? * 6#3", "posix",
     "nth_weekday_of_month_x_hash_n_unrepresentable_in_posix"),
    ("systemd", "Mon *-*-01 00:00:00", "posix",
     "systemd_and_dom_dow_unrepresentable_in_posix"),
    ("systemd", "Mon *-*-01 00:00:00", "quartz",
     "systemd_and_dom_dow_unrepresentable_in_quartz"),
    ("systemd", "*-*-* 12:00:30", "posix",
     "seconds_unrepresentable_in_posix"),
    ("systemd", "2028-01-01 12:00:00", "posix",
     "year_unrepresentable_in_posix"),
    ("systemd", "2100-01-01 12:00:00", "quartz",
     "year_unrepresentable_in_quartz"),
]


def _check_refusal(test, case):
    source, expr, target, code = case
    schedule = parse_expression(source, expr)
    with test.assertRaises(WPError) as caught:
        convert(schedule, target)
    test.assertEqual(caught.exception.code, code)
    test.assertEqual(caught.exception.exit_code, 3)


_add_table(RefusalTests, "test_refusal", REFUSALS, _check_refusal)


class EquivalenceTests(unittest.TestCase):
    def test_equivalent_across_dialects(self):
        a = parse_expression("posix", "0 12 * * MON")
        b = parse_expression("quartz", "0 0 12 ? * MON")
        result = equivalence(a, b, "Europe/Berlin", START, 366)
        self.assertTrue(result["equivalent"])
        self.assertIsNone(result["first_divergence_utc"])
        self.assertEqual(result["occurrences_a"], result["occurrences_b"])

    def test_first_divergence_reported(self):
        a = parse_expression("posix", "0 12 * * MON")
        b = parse_expression("posix", "0 12 * * TUE")
        result = equivalence(a, b, "UTC", START, 30)
        self.assertFalse(result["equivalent"])
        # 2026-01-05 is the first Monday after 2026-01-01.
        self.assertEqual(result["first_divergence_utc"],
                         "2026-01-05T12:00:00Z")
        self.assertEqual(result["divergence_in"], "a")

    def test_divergence_in_b(self):
        a = parse_expression("posix", "0 12 15 * *")
        b = parse_expression("posix", "0 12 14,15 * *")
        result = equivalence(a, b, "UTC", START, 60)
        self.assertFalse(result["equivalent"])
        self.assertEqual(result["first_divergence_utc"],
                         "2026-01-14T12:00:00Z")
        self.assertEqual(result["divergence_in"], "b")

    def test_posix_or_not_equivalent_to_systemd_and(self):
        a = parse_expression("posix", "0 0 13 * FRI")
        b = parse_expression("systemd", "Fri *-*-13 00:00:00")
        result = equivalence(a, b, "UTC", START, 366)
        self.assertFalse(result["equivalent"])

    def test_horizon_too_dense_refusal(self):
        a = parse_expression("quartz", "* * * * * ?")
        b = parse_expression("quartz", "* * * * * ?")
        with self.assertRaises(WPError) as caught:
            equivalence(a, b, "UTC", START, 366)
        self.assertEqual(caught.exception.code, "horizon_too_dense")
        self.assertEqual(caught.exception.exit_code, 3)

    def test_equiv_labels_policies(self):
        a = parse_expression("posix", "30 2 * * *")
        result = equivalence(a, a, "America/New_York",
                             datetime(2026, 3, 1, tzinfo=timezone.utc),
                             14, gap_policy="shift-forward",
                             overlap_policy="both")
        self.assertTrue(result["equivalent"])
        self.assertEqual(result["gap_policy"], "shift-forward")
        self.assertEqual(result["overlap_policy"], "both")


if __name__ == "__main__":
    unittest.main()
