"""Table-driven parser tests for all three dialects."""

import unittest

from whenproof import WPError, parse_expression


def _add_table(cls, prefix, cases, check):
    for index, case in enumerate(cases):
        def make(case=case):
            def test(self):
                check(self, case)
            return test
        setattr(cls, "%s_%02d" % (prefix, index), make())


class PosixParseTests(unittest.TestCase):
    pass


# (expression, attribute-path, expected) checked against normalized().
POSIX_VALID = [
    ("* * * * *", ("minutes",), list(range(60))),
    ("*/15 * * * *", ("minutes",), [0, 15, 30, 45]),
    ("0 9-17 * * *", ("hours",), list(range(9, 18))),
    ("0 9-17/2 * * *", ("hours",), [9, 11, 13, 15, 17]),
    ("0 0 1,15 * *", ("day_of_month", "clauses"),
     [{"kind": "set", "values": [1, 15]}]),
    ("0 0 * JAN *", ("months",), [1]),
    ("0 0 * JAN-MAR *", ("months",), [1, 2, 3]),
    ("0 0 * * MON", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("0 0 * * MON-FRI", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1, 2, 3, 4, 5]}]),
    ("0 0 * * 0", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0]}]),
    ("0 0 * * 7", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0]}]),
    ("0 0 * * 5-7", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0, 5, 6]}]),
    ("5/20 * * * *", ("minutes",), [5, 25, 45]),
    ("0 0 29 2 *", ("day_of_month", "clauses"),
     [{"kind": "set", "values": [29]}]),
    ("30 4 1,15 * 5", ("seconds",), [0]),
    ("0 0 * * sun", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0]}]),
    ("0 0 */2 * *", ("day_of_month", "star"), True),
    ("0 0 13 * FRI", ("day_semantics",), "posix-or"),
]


def _check_valid(test, case):
    expr, path, expected = case
    dialect = test.DIALECT
    value = parse_expression(dialect, expr).normalized()
    for key in path:
        value = value[key]
    test.assertEqual(value, expected)


PosixParseTests.DIALECT = "posix"
_add_table(PosixParseTests, "test_posix_valid", POSIX_VALID, _check_valid)


class QuartzParseTests(unittest.TestCase):
    DIALECT = "quartz"


QUARTZ_VALID = [
    ("0 0 12 * * ?", ("hours",), [12]),
    ("30 0 12 * * ?", ("seconds",), [30]),
    ("*/10 * * * * ?", ("seconds",), [0, 10, 20, 30, 40, 50]),
    ("0 0 12 ? * MON", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("0 0 12 ? * 2", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("0 0 12 ? * SUN", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0]}]),
    ("0 0 12 L * ?", ("day_of_month", "clauses"),
     [{"kind": "last_day", "offset": 0}]),
    ("0 0 12 L-3 * ?", ("day_of_month", "clauses"),
     [{"kind": "last_day", "offset": 3}]),
    ("0 0 12 LW * ?", ("day_of_month", "clauses"),
     [{"kind": "last_weekday"}]),
    ("0 0 12 15W * ?", ("day_of_month", "clauses"),
     [{"kind": "nearest_weekday", "day": 15}]),
    ("0 0 12 ? * 6L", ("day_of_week", "clauses"),
     [{"kind": "last_of_month", "weekday": 5}]),
    ("0 0 12 ? * FRIL", ("day_of_week", "clauses"),
     [{"kind": "last_of_month", "weekday": 5}]),
    ("0 0 12 ? * 6#3", ("day_of_week", "clauses"),
     [{"kind": "nth_of_month", "weekday": 5, "n": 3}]),
    ("0 0 12 ? * FRI#3", ("day_of_week", "clauses"),
     [{"kind": "nth_of_month", "weekday": 5, "n": 3}]),
    ("0 0 12 ? * L", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [6]}]),
    ("0 0 12 * * ? 2027", ("years",), [2027]),
    ("0 0 12 * * ? 2027-2030", ("years",), [2027, 2028, 2029, 2030]),
    ("0 0 12 15,L * ?", ("day_of_month", "clauses"),
     [{"kind": "set", "values": [15]}, {"kind": "last_day", "offset": 0}]),
    ("0 0 12 ? JAN MON", ("months",), [1]),
    ("0 15 10 ? * MON-FRI", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1, 2, 3, 4, 5]}]),
]

_add_table(QuartzParseTests, "test_quartz_valid", QUARTZ_VALID, _check_valid)


class SystemdParseTests(unittest.TestCase):
    DIALECT = "systemd"


SYSTEMD_VALID = [
    ("daily", ("hours",), [0]),
    ("hourly", ("minutes",), [0]),
    ("weekly", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("monthly", ("day_of_month", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("yearly", ("months",), [1]),
    ("quarterly", ("months",), [1, 4, 7, 10]),
    ("Mon *-*-* 12:00:00", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("Mon..Fri *-*-* 09:30", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1, 2, 3, 4, 5]}]),
    ("Sat,Sun *-*-* 10:00:00", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [0, 6]}]),
    ("*-01-01 00:00:00", ("months",), [1]),
    ("2027-06-15 08:00:00", ("years",), [2027]),
    ("12-24 12:00:00", ("months",), [12]),
    ("*-*-* 12:00:30", ("seconds",), [30]),
    ("*-*-* *:00:00", ("hours",), list(range(24))),
    ("*-*-01..07 00:00:00", ("day_of_month", "clauses"),
     [{"kind": "set", "values": [1, 2, 3, 4, 5, 6, 7]}]),
    ("*-*-* 09..17:00:00", ("hours",), list(range(9, 18))),
    ("*-*-* */2:00:00", ("hours",), list(range(0, 24, 2))),
    ("Monday *-*-* 00:00:00", ("day_of_week", "clauses"),
     [{"kind": "set", "values": [1]}]),
    ("@daily", ("hours",), [0]),
    ("*-*-* 00:00:00", ("day_semantics",), "systemd-and"),
]

_add_table(SystemdParseTests, "test_systemd_valid", SYSTEMD_VALID,
           _check_valid)


class InvalidParseTests(unittest.TestCase):
    pass


# (dialect, expression, expected error code)
INVALID = [
    ("posix", "60 * * * *", "value_out_of_range"),
    ("posix", "* 24 * * *", "value_out_of_range"),
    ("posix", "* * 0 * *", "value_out_of_range"),
    ("posix", "* * 32 * *", "value_out_of_range"),
    ("posix", "* * * 13 *", "value_out_of_range"),
    ("posix", "* * * * 8", "value_out_of_range"),
    ("posix", "*/0 * * * *", "zero_step"),
    ("posix", "10-5 * * * *", "inverted_range"),
    ("posix", "* * * FOO *", "unknown_name"),
    ("posix", "* * * * FUNDAY", "unknown_name"),
    ("posix", "* * * *", "wrong_field_count"),
    ("posix", "* * * * * *", "wrong_field_count"),
    ("posix", "a b c d e", "unknown_name"),
    ("posix", "1,,2 * * * *", "empty_list_item"),
    ("posix", "*,5 * * * *", "star_in_list"),
    ("posix", "-5 * * * *", "invalid_range"),
    ("posix", "5- * * * *", "invalid_range"),
    ("posix", "*/x * * * *", "invalid_step"),
    ("posix", "1/2/3 * * * *", "invalid_step"),
    ("quartz", "0 0 12 ? * ?", "both_day_fields_question_mark"),
    ("quartz", "0 0 12 15 * MON", "quartz_both_day_fields_restricted"),
    ("quartz", "0 0 12 ? * 6#6", "value_out_of_range"),
    ("quartz", "0 0 12 ? * 6#0", "value_out_of_range"),
    ("quartz", "0 0 12 32W * ?", "value_out_of_range"),
    ("quartz", "0 0 12 L-31 * ?", "value_out_of_range"),
    ("quartz", "0 0 12 * * ? 2200", "value_out_of_range"),
    ("quartz", "0 0 12 * *", "wrong_field_count"),
    ("quartz", "0 0 12 ?,15 * MON", "misplaced_question_mark"),
    ("quartz", "0 0 12 ? * 8", "value_out_of_range"),
    ("systemd", "Funday *-*-* 00:00:00", "unknown_name"),
    ("systemd", "*-*-* 25:00:00", "value_out_of_range"),
    ("systemd", "*-*-32 00:00:00", "value_out_of_range"),
    ("systemd", "Fri..Mon *-*-* 00:00:00", "inverted_range"),
    ("systemd", "12:00:00 Mon", "systemd_field_out_of_order"),
    ("systemd", "*-*-* 12:00:00:00", "invalid_systemd_time"),
    ("posix", "", "empty_expression"),
    ("posix", "0 0 * * *\x01", "control_character"),
]


def _check_invalid(test, case):
    dialect, expr, code = case
    with test.assertRaises(WPError) as caught:
        parse_expression(dialect, expr)
    test.assertEqual(caught.exception.code, code)
    test.assertEqual(caught.exception.exit_code, 2)


_add_table(InvalidParseTests, "test_invalid", INVALID, _check_invalid)


class ErrorPositionTests(unittest.TestCase):
    def test_field_index_and_position_reported(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("posix", "0 99 * * *")
        self.assertEqual(caught.exception.field_index, 1)
        self.assertEqual(caught.exception.position, 2)

    def test_position_in_later_field(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("quartz", "0 0 12 ? * 6#9")
        self.assertEqual(caught.exception.field_index, 5)
        self.assertEqual(caught.exception.position, 13)

    def test_length_cap(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("posix", "* " * 300)
        self.assertEqual(caught.exception.code, "expression_too_long")

    def test_systemd_tilde_is_coded_refusal(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("systemd", "*-*~01 00:00:00")
        self.assertEqual(caught.exception.code,
                         "systemd_tilde_outside_subset")
        self.assertEqual(caught.exception.exit_code, 3)

    def test_systemd_timezone_suffix_is_coded_refusal(self):
        with self.assertRaises(WPError) as caught:
            parse_expression("systemd", "*-*-* 12:00:00 Europe/Berlin")
        self.assertEqual(caught.exception.code,
                         "systemd_timezone_suffix_outside_subset")
        self.assertEqual(caught.exception.exit_code, 3)


if __name__ == "__main__":
    unittest.main()
