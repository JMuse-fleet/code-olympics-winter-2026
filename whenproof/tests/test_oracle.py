"""Property tests against an independent brute-force scanner oracle.

The oracle shares no occurrence-generation code with the implementation:
it steps through UTC one minute (or one second, when the schedule has
non-zero seconds) at a time, converts each instant to local time, and
applies a separately written field-membership predicate built only from
the normalized parse output. It therefore naturally produces both
overlap occurrences and no gap occurrences, and is compared against
``occurrences_between`` with gap=skip, overlap=both.
"""

import calendar
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from whenproof import occurrences_between, parse_expression


def _oracle_dom_clause(clause, local):
    kind = clause["kind"]
    if kind == "any":
        return True
    if kind == "set":
        return local.day in clause["values"]
    last = calendar.monthrange(local.year, local.month)[1]
    if kind == "last_day":
        return local.day == last - clause["offset"]
    if kind == "last_weekday":
        day = last
        while datetime(local.year, local.month, day).weekday() >= 5:
            day -= 1
        return local.day == day
    if kind == "nearest_weekday":
        target = min(clause["day"], last)
        weekday = datetime(local.year, local.month, target).weekday()
        if weekday == 5:
            target = target - 1 if target > 1 else target + 2
        elif weekday == 6:
            target = target + 1 if target < last else target - 2
        return local.day == target
    raise AssertionError(kind)


def _oracle_dow_clause(clause, local):
    kind = clause["kind"]
    cron_dow = (local.weekday() + 1) % 7
    if kind == "any":
        return True
    if kind == "set":
        return cron_dow in clause["values"]
    last = calendar.monthrange(local.year, local.month)[1]
    if kind == "last_of_month":
        return cron_dow == clause["weekday"] and local.day + 7 > last
    if kind == "nth_of_month":
        return cron_dow == clause["weekday"] and \
            (local.day - 1) // 7 + 1 == clause["n"]
    raise AssertionError(kind)


def _oracle_matches(normalized, local):
    if local.second not in normalized["seconds"]:
        return False
    if local.minute not in normalized["minutes"]:
        return False
    if local.hour not in normalized["hours"]:
        return False
    if local.month not in normalized["months"]:
        return False
    if normalized["years"] is not None \
            and local.year not in normalized["years"]:
        return False
    dom = any(_oracle_dom_clause(c, local)
              for c in normalized["day_of_month"]["clauses"])
    dow = any(_oracle_dow_clause(c, local)
              for c in normalized["day_of_week"]["clauses"])
    if normalized["day_semantics"] == "posix-or" \
            and normalized["day_of_month"]["restricted"] \
            and normalized["day_of_week"]["restricted"] \
            and not normalized["day_of_month"]["star"] \
            and not normalized["day_of_week"]["star"]:
        return dom or dow
    return dom and dow


def _oracle_scan(schedule, tz_name, start, days):
    normalized = schedule.normalized()
    tz = ZoneInfo(tz_name)
    step_seconds = 60 if normalized["seconds"] == [0] else 1
    end = start + timedelta(days=days)
    found = []
    instant = start + timedelta(seconds=step_seconds)
    while instant <= end:
        local = instant.astimezone(tz).replace(tzinfo=None)
        if _oracle_matches(normalized, local):
            found.append(instant)
        instant += timedelta(seconds=step_seconds)
    return found


class OraclePropertyTests(unittest.TestCase):
    def _check(self, dialect, expr, tz_name, start_iso, days):
        schedule = parse_expression(dialect, expr)
        start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        expected = _oracle_scan(schedule, tz_name, start, days)
        occurrences, _, _, _ = occurrences_between(
            schedule, tz_name, start, days,
            gap_policy="skip", overlap_policy="both")
        actual = [utc for utc, _ in occurrences]
        self.assertEqual(actual, expected)
        self.assertGreater(len(actual), 0)

    # POSIX across three timezones, one DST transition each.
    def test_oracle_posix_new_york_spring(self):
        self._check("posix", "30 2 * * *", "America/New_York",
                    "2026-03-05T00:00:00Z", 6)

    def test_oracle_posix_berlin_fall(self):
        self._check("posix", "30 2 * * *", "Europe/Berlin",
                    "2026-10-22T00:00:00Z", 6)

    def test_oracle_posix_lord_howe_spring(self):
        self._check("posix", "15 2 * * *", "Australia/Lord_Howe",
                    "2026-10-01T00:00:00Z", 6)

    def test_oracle_posix_or_semantics_new_york(self):
        self._check("posix", "0 0 13 * FRI", "America/New_York",
                    "2026-03-01T00:00:00Z", 20)

    def test_oracle_posix_star_step_berlin(self):
        self._check("posix", "0 0 */2 * MON", "Europe/Berlin",
                    "2026-03-20T00:00:00Z", 21)

    # Quartz across three timezones, one DST transition each.
    def test_oracle_quartz_new_york_fall_seconds(self):
        self._check("quartz", "30 30 1 ? * *", "America/New_York",
                    "2026-10-30T00:00:00Z", 3)

    def test_oracle_quartz_berlin_spring(self):
        self._check("quartz", "0 30 2 ? * *", "Europe/Berlin",
                    "2026-03-26T00:00:00Z", 6)

    def test_oracle_quartz_lord_howe_fall(self):
        self._check("quartz", "0 45 1 ? * *", "Australia/Lord_Howe",
                    "2026-04-02T00:00:00Z", 6)

    def test_oracle_quartz_nth_weekday_berlin(self):
        self._check("quartz", "0 0 12 ? * 6#3", "Europe/Berlin",
                    "2026-03-01T00:00:00Z", 60)

    def test_oracle_quartz_last_weekday_new_york(self):
        self._check("quartz", "0 0 12 LW * ?", "America/New_York",
                    "2026-10-01T00:00:00Z", 60)

    def test_oracle_quartz_nearest_weekday_lord_howe(self):
        self._check("quartz", "0 0 12 15W * ?", "Australia/Lord_Howe",
                    "2026-09-01T00:00:00Z", 60)

    def test_oracle_systemd_and_berlin(self):
        self._check("systemd", "Mon *-*-01 02:30:00", "Europe/Berlin",
                    "2026-01-01T00:00:00Z", 200)


if __name__ == "__main__":
    unittest.main()
