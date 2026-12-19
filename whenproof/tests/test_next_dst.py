"""Occurrence generation: DST policies, leap years, L/W/# edges."""

import unittest
from datetime import datetime, timezone

from whenproof import WPError, next_occurrences, parse_expression
from whenproof.core import occurrence_dict


def _next(dialect, expr, tz, after, count=3, gap="skip", overlap="first"):
    schedule = parse_expression(dialect, expr)
    start = datetime.fromisoformat(after.replace("Z", "+00:00"))
    occurrences, zone = next_occurrences(schedule, tz, start, count,
                                         gap, overlap)
    return [occurrence_dict(utc, label, zone)
            for utc, label in occurrences]


def _utcs(rows):
    return [row["utc"] for row in rows]


class DstGapTests(unittest.TestCase):
    def test_new_york_spring_forward_skip(self):
        rows = _next("posix", "30 2 * * *", "America/New_York",
                     "2026-03-07T00:00:00Z", gap="skip")
        self.assertEqual(_utcs(rows), [
            "2026-03-07T07:30:00Z",
            "2026-03-09T06:30:00Z",
            "2026-03-10T06:30:00Z",
        ])

    def test_new_york_spring_forward_shift_forward(self):
        rows = _next("posix", "30 2 * * *", "America/New_York",
                     "2026-03-07T00:00:00Z", gap="shift-forward")
        self.assertEqual(rows[1]["utc"], "2026-03-08T07:30:00Z")
        self.assertEqual(rows[1]["local"], "2026-03-08T03:30:00")
        self.assertEqual(rows[1]["kind"], "gap_shift_forward")

    def test_new_york_spring_forward_shift_backward(self):
        rows = _next("posix", "30 2 * * *", "America/New_York",
                     "2026-03-07T00:00:00Z", gap="shift-backward")
        self.assertEqual(rows[1]["utc"], "2026-03-08T06:30:00Z")
        self.assertEqual(rows[1]["local"], "2026-03-08T01:30:00")
        self.assertEqual(rows[1]["kind"], "gap_shift_backward")

    def test_berlin_spring_forward_skip(self):
        # 2026-03-29 02:30 does not exist in Europe/Berlin.
        rows = _next("posix", "30 2 * * *", "Europe/Berlin",
                     "2026-03-28T00:00:00Z", gap="skip")
        self.assertEqual(_utcs(rows), [
            "2026-03-28T01:30:00Z",
            "2026-03-30T00:30:00Z",
            "2026-03-31T00:30:00Z",
        ])

    def test_berlin_spring_forward_shift_forward(self):
        rows = _next("posix", "30 2 * * *", "Europe/Berlin",
                     "2026-03-28T00:00:00Z", gap="shift-forward")
        self.assertEqual(rows[1]["local"], "2026-03-29T03:30:00")
        self.assertEqual(rows[1]["kind"], "gap_shift_forward")

    def test_lord_howe_half_hour_gap_skip(self):
        # 2026-10-04 clocks jump 02:00 -> 02:30 (+10:30 -> +11:00).
        rows = _next("posix", "15 2 * * *", "Australia/Lord_Howe",
                     "2026-10-02T00:00:00Z", gap="skip")
        self.assertEqual(_utcs(rows), [
            "2026-10-02T15:45:00Z",
            "2026-10-04T15:15:00Z",
            "2026-10-05T15:15:00Z",
        ])

    def test_lord_howe_half_hour_gap_shift_forward(self):
        rows = _next("posix", "15 2 * * *", "Australia/Lord_Howe",
                     "2026-10-02T00:00:00Z", gap="shift-forward")
        self.assertEqual(rows[1]["local"], "2026-10-04T02:45:00")
        self.assertEqual(rows[1]["utc_offset"], "+11:00")

    def test_lord_howe_half_hour_gap_shift_backward(self):
        rows = _next("posix", "15 2 * * *", "Australia/Lord_Howe",
                     "2026-10-02T00:00:00Z", gap="shift-backward")
        self.assertEqual(rows[1]["local"], "2026-10-04T01:45:00")
        self.assertEqual(rows[1]["utc_offset"], "+10:30")

    def test_apia_skipped_day_skip(self):
        # 2011-12-30 was skipped entirely in Pacific/Apia.
        rows = _next("posix", "0 12 * * *", "Pacific/Apia",
                     "2011-12-29T00:00:00Z", gap="skip")
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2011-12-29", "2011-12-31", "2012-01-01"])

    def test_apia_skipped_day_shift_forward_merges(self):
        rows = _next("posix", "0 12 * * *", "Pacific/Apia",
                     "2011-12-29T00:00:00Z", gap="shift-forward")
        # The shifted 2011-12-30 noon coincides with 2011-12-31 noon and
        # is deduplicated, labelled with the gap policy that produced it.
        self.assertEqual(rows[1]["local"], "2011-12-31T12:00:00")
        self.assertEqual(rows[1]["kind"], "gap_shift_forward")
        self.assertEqual(rows[1]["utc_offset"], "+14:00")


class DstOverlapTests(unittest.TestCase):
    def test_new_york_fall_back_first(self):
        rows = _next("posix", "30 1 * * *", "America/New_York",
                     "2026-10-31T00:00:00Z", overlap="first")
        self.assertEqual(_utcs(rows), [
            "2026-10-31T05:30:00Z",
            "2026-11-01T05:30:00Z",
            "2026-11-02T06:30:00Z",
        ])
        self.assertEqual(rows[1]["kind"], "overlap_first")

    def test_new_york_fall_back_second(self):
        rows = _next("posix", "30 1 * * *", "America/New_York",
                     "2026-10-31T00:00:00Z", overlap="second")
        self.assertEqual(rows[1]["utc"], "2026-11-01T06:30:00Z")
        self.assertEqual(rows[1]["kind"], "overlap_second")

    def test_new_york_fall_back_both(self):
        rows = _next("posix", "30 1 * * *", "America/New_York",
                     "2026-10-31T00:00:00Z", overlap="both")
        self.assertEqual(_utcs(rows), [
            "2026-10-31T05:30:00Z",
            "2026-11-01T05:30:00Z",
            "2026-11-01T06:30:00Z",
        ])

    def test_berlin_fall_back_both(self):
        # 2026-10-25 02:30 occurs twice in Europe/Berlin.
        rows = _next("posix", "30 2 * * *", "Europe/Berlin",
                     "2026-10-24T00:00:00Z", overlap="both")
        self.assertEqual(_utcs(rows), [
            "2026-10-24T00:30:00Z",
            "2026-10-25T00:30:00Z",
            "2026-10-25T01:30:00Z",
        ])

    def test_lord_howe_half_hour_overlap_both(self):
        # 2026-04-05 clocks fall back 02:00 -> 01:30 (+11:00 -> +10:30).
        rows = _next("posix", "45 1 * * *", "Australia/Lord_Howe",
                     "2026-04-04T00:00:00Z", overlap="both")
        self.assertEqual(_utcs(rows), [
            "2026-04-04T14:45:00Z",
            "2026-04-04T15:15:00Z",
            "2026-04-05T15:15:00Z",
        ])
        self.assertEqual(rows[0]["utc_offset"], "+11:00")
        self.assertEqual(rows[1]["utc_offset"], "+10:30")


class OffsetAndCalendarTests(unittest.TestCase):
    def test_kathmandu_quarter_hour_offset(self):
        rows = _next("posix", "0 12 * * *", "Asia/Kathmandu",
                     "2026-01-01T00:00:00Z", count=2)
        self.assertEqual(_utcs(rows), ["2026-01-01T06:15:00Z",
                                       "2026-01-02T06:15:00Z"])
        self.assertEqual(rows[0]["utc_offset"], "+05:45")

    def test_leap_day(self):
        rows = _next("posix", "0 0 29 2 *", "UTC",
                     "2027-01-01T00:00:00Z", count=2)
        self.assertEqual(_utcs(rows), ["2028-02-29T00:00:00Z",
                                       "2032-02-29T00:00:00Z"])

    def test_year_2100_is_not_a_leap_year(self):
        rows = _next("posix", "0 0 29 2 *", "UTC",
                     "2096-03-01T00:00:00Z", count=1)
        self.assertEqual(_utcs(rows), ["2104-02-29T00:00:00Z"])

    def test_feb_30_never_occurs_refusal(self):
        with self.assertRaises(WPError) as caught:
            _next("posix", "0 0 30 2 *", "UTC",
                  "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(caught.exception.code,
                         "no_occurrence_within_horizon")
        self.assertEqual(caught.exception.exit_code, 3)

    def test_posix_dom_dow_or_semantics(self):
        # 13th of month OR Friday: June 2026 Fridays are 5,12,19,26 and
        # the 13th is a Saturday, so both kinds of day appear.
        rows = _next("posix", "0 0 13 * FRI", "UTC",
                     "2026-06-01T00:00:00Z", count=5)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-06-05", "2026-06-12", "2026-06-13",
                          "2026-06-19", "2026-06-26"])

    def test_posix_star_step_is_and_semantics(self):
        # */2 day-of-month (odd days) AND Monday.
        rows = _next("posix", "0 0 */2 * MON", "UTC",
                     "2026-05-31T00:00:00Z", count=3)
        # Mondays in June 2026: 1, 8, 15, 22, 29; odd ones: 1, 15, 29.
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-06-01", "2026-06-15", "2026-06-29"])

    def test_strictly_after(self):
        rows = _next("posix", "0 12 * * *", "UTC",
                     "2026-01-01T12:00:00Z", count=1)
        self.assertEqual(_utcs(rows), ["2026-01-02T12:00:00Z"])

    def test_quartz_year_restriction(self):
        rows = _next("quartz", "0 0 12 1 1 ? 2028", "UTC",
                     "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(_utcs(rows), ["2028-01-01T12:00:00Z"])

    def test_quartz_seconds(self):
        rows = _next("quartz", "30 0 12 * * ?", "UTC",
                     "2026-01-01T00:00:00Z", count=2)
        self.assertEqual(_utcs(rows), ["2026-01-01T12:00:30Z",
                                       "2026-01-02T12:00:30Z"])

    def test_systemd_and_semantics(self):
        # Monday AND the 1st: 2026-06-01 is a Monday; next is 2027-02-01.
        rows = _next("systemd", "Mon *-*-01 00:00:00", "UTC",
                     "2026-01-01T00:00:00Z", count=2)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-06-01", "2027-02-01"])


class MonthEndConstructTests(unittest.TestCase):
    def test_last_day_of_month(self):
        rows = _next("quartz", "0 0 12 L * ?", "UTC",
                     "2026-01-15T00:00:00Z", count=3)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-01-31", "2026-02-28", "2026-03-31"])

    def test_last_day_leap_february(self):
        rows = _next("quartz", "0 0 12 L 2 ?", "UTC",
                     "2027-01-01T00:00:00Z", count=2)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2027-02-28", "2028-02-29"])

    def test_last_day_offset(self):
        rows = _next("quartz", "0 0 12 L-2 * ?", "UTC",
                     "2026-01-15T00:00:00Z", count=2)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-01-29", "2026-02-26"])

    def test_last_weekday(self):
        # Jan 2026 ends Sat 31st -> Fri 30th. Feb 2026 ends Sat 28th
        # -> Fri 27th. Mar 2026 ends Tue 31st -> Tue 31st.
        rows = _next("quartz", "0 0 12 LW * ?", "UTC",
                     "2026-01-15T00:00:00Z", count=3)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-01-30", "2026-02-27", "2026-03-31"])

    def test_nearest_weekday_saturday(self):
        # 2026-08-15 is a Saturday -> Friday 2026-08-14.
        rows = _next("quartz", "0 0 12 15W 8 ?", "UTC",
                     "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(rows[0]["local"][:10], "2026-08-14")

    def test_nearest_weekday_sunday(self):
        # 2026-02-15 is a Sunday -> Monday 2026-02-16.
        rows = _next("quartz", "0 0 12 15W 2 ?", "UTC",
                     "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(rows[0]["local"][:10], "2026-02-16")

    def test_nearest_weekday_first_of_month_saturday(self):
        # 2026-08-01 is a Saturday; 1W must not cross into July,
        # so it becomes Monday 2026-08-03.
        rows = _next("quartz", "0 0 12 1W 8 ?", "UTC",
                     "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(rows[0]["local"][:10], "2026-08-03")

    def test_nearest_weekday_last_day_sunday(self):
        # 2026-05-31 is a Sunday; 31W must not cross into June,
        # so it becomes Friday 2026-05-29.
        rows = _next("quartz", "0 0 12 31W 5 ?", "UTC",
                     "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(rows[0]["local"][:10], "2026-05-29")

    def test_last_friday_of_month(self):
        rows = _next("quartz", "0 0 12 ? * 6L", "UTC",
                     "2026-01-01T00:00:00Z", count=3)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-01-30", "2026-02-27", "2026-03-27"])

    def test_third_friday_of_month(self):
        rows = _next("quartz", "0 0 12 ? * 6#3", "UTC",
                     "2026-01-01T00:00:00Z", count=3)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-01-16", "2026-02-20", "2026-03-20"])

    def test_fifth_monday_skips_short_months(self):
        # Months with a 5th Monday in 2026: Mar (30), Jun (29), Aug (31),
        # Nov (30). Feb/Apr/May have only four Mondays.
        rows = _next("quartz", "0 0 12 ? * 2#5", "UTC",
                     "2026-01-01T00:00:00Z", count=4)
        self.assertEqual([row["local"][:10] for row in rows],
                         ["2026-03-30", "2026-06-29", "2026-08-31",
                          "2026-11-30"])

    def test_dense_schedule_next_not_capped_by_equiv_limit(self):
        rows = _next("quartz", "* * * * * ?", "UTC",
                     "2026-01-01T00:00:00Z", count=5)
        self.assertEqual(_utcs(rows), [
            "2026-01-01T00:00:01Z", "2026-01-01T00:00:02Z",
            "2026-01-01T00:00:03Z", "2026-01-01T00:00:04Z",
            "2026-01-01T00:00:05Z"])

    def test_unknown_timezone_coded(self):
        with self.assertRaises(WPError) as caught:
            _next("posix", "0 12 * * *", "Not/AZone",
                  "2026-01-01T00:00:00Z", count=1)
        self.assertEqual(caught.exception.code, "unknown_timezone")


if __name__ == "__main__":
    unittest.main()
