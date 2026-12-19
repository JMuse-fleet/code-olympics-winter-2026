"""WhenProof core: cron-dialect parsing, occurrence generation, conversion.

Standard library only. No network, no eval, deterministic output.

Dialects
--------
posix   : 5 fields ``minute hour day-of-month month day-of-week`` with
          Vixie-cron day-of-month/day-of-week OR semantics when both
          fields are restricted (neither begins with ``*``).
quartz  : 6 or 7 fields ``second minute hour day-of-month month
          day-of-week [year]`` with ``?``, ``L``, ``LW``, ``L-n``,
          ``nW``, ``xL`` and ``x#n`` constructs.
systemd : a documented subset of systemd ``OnCalendar`` syntax
          (see README.md). Day-of-month and weekday combine with AND
          semantics, as in systemd itself.

Every failure is a coded :class:`WPError` carrying, where applicable,
the zero-based field index and the character position in the original
expression. Conversions that cannot be exact raise :class:`Refusal`
naming the unrepresentable construct; nothing is silently changed.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_EXPRESSION_LEN = 512
MAX_FIELD_LEN = 128
MAX_LIST_ITEMS = 64
MAX_COUNT = 1000
MAX_HORIZON_DAYS = 3660
MAX_EQUIV_OCCURRENCES = 250000
SEARCH_YEARS = 10

MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
# POSIX day-of-week numbering: 0 and 7 are Sunday.
POSIX_DOW_NAMES = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6,
}
# Quartz day-of-week numbering: 1 is Sunday .. 7 is Saturday.
QUARTZ_DOW_NAMES = {
    "SUN": 1, "MON": 2, "TUE": 3, "WED": 4, "THU": 5, "FRI": 6, "SAT": 7,
}
DOW_LABELS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
SYSTEMD_WEEKDAYS = {
    "SUN": 0, "SUNDAY": 0, "MON": 1, "MONDAY": 1, "TUE": 2, "TUESDAY": 2,
    "WED": 3, "WEDNESDAY": 3, "THU": 4, "THURSDAY": 4, "FRI": 5,
    "FRIDAY": 5, "SAT": 6, "SATURDAY": 6,
}
SYSTEMD_WEEKDAY_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

# systemd aliases (documented subset). Values are exact expansions.
SYSTEMD_ALIASES = {
    "minutely": "*-*-* *:*:00",
    "hourly": "*-*-* *:00:00",
    "daily": "*-*-* 00:00:00",
    "weekly": "Mon *-*-* 00:00:00",
    "monthly": "*-*-01 00:00:00",
    "yearly": "*-01-01 00:00:00",
    "annually": "*-01-01 00:00:00",
    "quarterly": "*-01,04,07,10-01 00:00:00",
    "semiannually": "*-01,07-01 00:00:00",
}

GAP_POLICIES = ("skip", "shift-forward", "shift-backward")
OVERLAP_POLICIES = ("first", "second", "both")
DIALECTS = ("posix", "quartz", "systemd")


class WPError(Exception):
    """Coded error. exit_code 2 = parse error, 3 = refusal, 4 = usage."""

    exit_code = 2

    def __init__(self, code, message, field_index=None, position=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field_index = field_index
        self.position = position

    def as_dict(self):
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "field_index": self.field_index,
                "position": self.position,
            }
        }


class Refusal(WPError):
    """A well-formed request that cannot be honoured exactly."""

    exit_code = 3


class UsageError(WPError):
    exit_code = 4


# --------------------------------------------------------------------------
# Schedule model
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Schedule:
    dialect: str
    seconds: frozenset
    minutes: frozenset
    hours: frozenset
    months: frozenset
    years: object  # frozenset[int] or None for "every year"
    dom_clauses: tuple
    dom_restricted: bool
    dow_clauses: tuple
    dow_restricted: bool
    semantics: str
    dom_star: bool = False
    dow_star: bool = False  # "posix-or" | "quartz" | "systemd-and"

    def normalized(self):
        return {
            "dialect": self.dialect,
            "seconds": sorted(self.seconds),
            "minutes": sorted(self.minutes),
            "hours": sorted(self.hours),
            "months": sorted(self.months),
            "years": None if self.years is None else sorted(self.years),
            "day_of_month": {
                "restricted": self.dom_restricted,
                "star": self.dom_star,
                "clauses": [_clause_dict(c) for c in self.dom_clauses],
            },
            "day_of_week": {
                "restricted": self.dow_restricted,
                "star": self.dow_star,
                "clauses": [_clause_dict(c) for c in self.dow_clauses],
            },
            "day_semantics": self.semantics,
        }


def _clause_dict(clause):
    kind = clause[0]
    if kind == "any":
        return {"kind": "any"}
    if kind == "set":
        return {"kind": "set", "values": sorted(clause[1])}
    if kind == "last_day":
        return {"kind": "last_day", "offset": clause[1]}
    if kind == "last_weekday":
        return {"kind": "last_weekday"}
    if kind == "nearest_weekday":
        return {"kind": "nearest_weekday", "day": clause[1]}
    if kind == "last_of_month":
        return {"kind": "last_of_month", "weekday": clause[1]}
    if kind == "nth_of_month":
        return {"kind": "nth_of_month", "weekday": clause[1], "n": clause[2]}
    raise AssertionError(kind)


def _cron_dow(d):
    """Python date -> cron weekday (Sunday=0 .. Saturday=6)."""
    return (d.weekday() + 1) % 7


def _dom_clause_matches(clause, d):
    kind = clause[0]
    if kind == "any":
        return True
    if kind == "set":
        return d.day in clause[1]
    last = calendar.monthrange(d.year, d.month)[1]
    if kind == "last_day":
        return d.day == last - clause[1]
    if kind == "last_weekday":
        day = last
        while date(d.year, d.month, day).weekday() >= 5:
            day -= 1
        return d.day == day
    if kind == "nearest_weekday":
        target = min(clause[1], last)
        wd = date(d.year, d.month, target).weekday()
        if wd == 5:  # Saturday -> Friday before (unless that leaves month)
            target = target - 1 if target > 1 else target + 2
        elif wd == 6:  # Sunday -> Monday after (unless that leaves month)
            target = target + 1 if target < last else target - 2
        return d.day == target
    raise AssertionError(kind)


def _dow_clause_matches(clause, d):
    kind = clause[0]
    if kind == "any":
        return True
    if kind == "set":
        return _cron_dow(d) in clause[1]
    if kind == "last_of_month":
        last = calendar.monthrange(d.year, d.month)[1]
        return _cron_dow(d) == clause[1] and d.day + 7 > last
    if kind == "nth_of_month":
        return _cron_dow(d) == clause[1] and (d.day - 1) // 7 + 1 == clause[2]
    raise AssertionError(kind)


def date_matches(schedule, d):
    if d.month not in schedule.months:
        return False
    if schedule.years is not None and d.year not in schedule.years:
        return False
    dom = any(_dom_clause_matches(c, d) for c in schedule.dom_clauses)
    dow = any(_dow_clause_matches(c, d) for c in schedule.dow_clauses)
    if schedule.semantics == "posix-or" and schedule.dom_restricted \
            and schedule.dow_restricted and not schedule.dom_star \
            and not schedule.dow_star:
        return dom or dow
    return dom and dow


# --------------------------------------------------------------------------
# Low-level field parsing with coded, positioned errors
# --------------------------------------------------------------------------

def _check_expression(expr):
    if not isinstance(expr, str):
        raise WPError("expression_not_text", "expression must be text")
    if len(expr) > MAX_EXPRESSION_LEN:
        raise WPError(
            "expression_too_long",
            "expression length %d exceeds cap %d" % (len(expr), MAX_EXPRESSION_LEN),
            position=MAX_EXPRESSION_LEN,
        )
    for i, ch in enumerate(expr):
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            if ch in "\t":
                continue
            raise WPError(
                "control_character",
                "control character U+%04X is not allowed" % ord(ch),
                position=i,
            )
    if not expr.strip():
        raise WPError("empty_expression", "expression is empty", position=0)


def _split_fields(expr):
    """Split on whitespace, returning [(field_text, char_offset), ...]."""
    fields = []
    for match in re.finditer(r"\S+", expr):
        fields.append((match.group(0), match.start()))
    return fields


def _parse_atom(text, lo, hi, names, field_index, position):
    upper = text.upper()
    if names and upper in names:
        return names[upper]
    if not text.isdigit() or len(text) > 9:
        if text.isalpha():
            raise WPError(
                "unknown_name",
                "unknown name %r" % text,
                field_index=field_index, position=position,
            )
        raise WPError(
            "invalid_value",
            "invalid value %r" % text,
            field_index=field_index, position=position,
        )
    value = int(text)
    if value < lo or value > hi:
        raise WPError(
            "value_out_of_range",
            "value %d out of range %d-%d" % (value, lo, hi),
            field_index=field_index, position=position,
        )
    return value


def _parse_item_set(item, lo, hi, names, field_index, position,
                    range_sep="-"):
    """Parse one list item: ``*``, ``a``, ``a-b``, each optionally ``/step``.

    Returns a set of raw values in [lo, hi]. ``a/step`` means ``a-hi/step``.
    """
    if not item:
        raise WPError("empty_list_item", "empty list item",
                      field_index=field_index, position=position)
    if len(item) > 64:
        raise WPError("field_too_long", "list item exceeds 64 characters",
                      field_index=field_index, position=position)
    parts = item.split("/")
    if len(parts) > 2:
        raise WPError("invalid_step", "more than one '/' in %r" % item,
                      field_index=field_index, position=position)
    base = parts[0]
    step = 1
    if len(parts) == 2:
        step_text = parts[1]
        step_pos = position + len(base) + 1
        if not step_text.isdigit() or len(step_text) > 9:
            raise WPError("invalid_step", "invalid step %r" % step_text,
                          field_index=field_index, position=step_pos)
        step = int(step_text)
        if step == 0:
            raise WPError("zero_step", "step must not be zero",
                          field_index=field_index, position=step_pos)
        if step > 10000:
            raise WPError("step_too_large", "step %d exceeds cap 10000" % step,
                          field_index=field_index, position=step_pos)
    if base == "*":
        start, end = lo, hi
    elif range_sep in base:
        pieces = base.split(range_sep)
        if len(pieces) != 2 or not pieces[0] or not pieces[1]:
            raise WPError("invalid_range", "invalid range %r" % base,
                          field_index=field_index, position=position)
        start = _parse_atom(pieces[0], lo, hi, names, field_index, position)
        end = _parse_atom(pieces[1], lo, hi, names, field_index,
                          position + len(pieces[0]) + len(range_sep))
        if start > end:
            raise WPError(
                "inverted_range",
                "range start %d is after range end %d" % (start, end),
                field_index=field_index, position=position,
            )
    else:
        start = _parse_atom(base, lo, hi, names, field_index, position)
        end = hi if len(parts) == 2 else start
    return set(range(start, end + 1, step))


def _parse_set_field(field, lo, hi, names, field_index, offset,
                     range_sep="-"):
    """Parse a whole comma-list field. Returns (frozenset, star_prefixed)."""
    if len(field) > MAX_FIELD_LEN:
        raise WPError("field_too_long",
                      "field exceeds %d characters" % MAX_FIELD_LEN,
                      field_index=field_index, position=offset)
    items = field.split(",")
    if len(items) > MAX_LIST_ITEMS:
        raise WPError("too_many_list_items",
                      "list exceeds %d items" % MAX_LIST_ITEMS,
                      field_index=field_index, position=offset)
    values = set()
    pos = offset
    for item in items:
        if item.startswith("*") and len(items) > 1:
            raise WPError("star_in_list",
                          "'*' must not appear inside a list",
                          field_index=field_index, position=pos)
        values |= _parse_item_set(item, lo, hi, names, field_index, pos,
                                  range_sep=range_sep)
        pos += len(item) + 1
    star = field == "*" or field.startswith("*/")
    return frozenset(values), star


def _require_field_count(fields, allowed, dialect):
    if len(fields) not in allowed:
        raise WPError(
            "wrong_field_count",
            "%s expression needs %s fields, got %d"
            % (dialect, " or ".join(str(a) for a in allowed), len(fields)),
            field_index=min(len(fields), max(allowed)),
            position=fields[-1][1] if fields else 0,
        )


# --------------------------------------------------------------------------
# POSIX
# --------------------------------------------------------------------------

def parse_posix(expr):
    _check_expression(expr)
    fields = _split_fields(expr)
    _require_field_count(fields, (5,), "posix")
    (minute_f, minute_o), (hour_f, hour_o), (dom_f, dom_o), \
        (month_f, month_o), (dow_f, dow_o) = fields
    minutes, _ = _parse_set_field(minute_f, 0, 59, None, 0, minute_o)
    hours, _ = _parse_set_field(hour_f, 0, 23, None, 1, hour_o)
    dom_values, dom_star = _parse_set_field(dom_f, 1, 31, None, 2, dom_o)
    months, _ = _parse_set_field(month_f, 1, 12, MONTH_NAMES, 3, month_o)
    dow_raw, dow_star = _parse_set_field(dow_f, 0, 7, POSIX_DOW_NAMES, 4, dow_o)
    dow_values = frozenset(0 if v == 7 else v for v in dow_raw)
    return Schedule(
        dialect="posix",
        seconds=frozenset({0}),
        minutes=minutes, hours=hours, months=months, years=None,
        dom_clauses=(("any",),) if dom_star and len(dom_values) == 31
        else (("set", dom_values),),
        dom_restricted=not (dom_star and len(dom_values) == 31),
        dom_star=dom_star,
        dow_clauses=(("any",),) if dow_star and len(dow_values) == 7
        else (("set", dow_values),),
        dow_restricted=not (dow_star and len(dow_values) == 7),
        dow_star=dow_star,
        semantics="posix-or",
    )


# --------------------------------------------------------------------------
# Quartz
# --------------------------------------------------------------------------

def _parse_quartz_dom(field, field_index, offset):
    if field == "?":
        return (("any",),), False
    if len(field) > MAX_FIELD_LEN:
        raise WPError("field_too_long", "field too long",
                      field_index=field_index, position=offset)
    items = field.split(",")
    if len(items) > MAX_LIST_ITEMS:
        raise WPError("too_many_list_items", "too many list items",
                      field_index=field_index, position=offset)
    clauses = []
    plain = set()
    pos = offset
    for item in items:
        upper = item.upper()
        if upper == "L":
            clauses.append(("last_day", 0))
        elif upper in ("LW", "WL"):
            clauses.append(("last_weekday",))
        elif re.fullmatch(r"L-(\d{1,2})", upper):
            offset_days = int(upper[2:])
            if offset_days > 30:
                raise WPError("value_out_of_range",
                              "L offset %d out of range 0-30" % offset_days,
                              field_index=field_index, position=pos)
            clauses.append(("last_day", offset_days))
        elif re.fullmatch(r"(\d{1,2})W", upper):
            day = int(upper[:-1])
            if day < 1 or day > 31:
                raise WPError("value_out_of_range",
                              "W day %d out of range 1-31" % day,
                              field_index=field_index, position=pos)
            clauses.append(("nearest_weekday", day))
        elif "?" in item:
            raise WPError("misplaced_question_mark",
                          "'?' must be the whole field",
                          field_index=field_index, position=pos)
        elif any(ch in upper for ch in "LW#"):
            raise WPError("invalid_construct",
                          "invalid day-of-month construct %r" % item,
                          field_index=field_index, position=pos)
        else:
            if item.startswith("*") and len(items) > 1:
                raise WPError("star_in_list", "'*' must not be in a list",
                              field_index=field_index, position=pos)
            plain |= _parse_item_set(item, 1, 31, None, field_index, pos)
        pos += len(item) + 1
    if plain:
        clauses.insert(0, ("set", frozenset(plain)))
    star = field == "*" or field.startswith("*/")
    if star and not clauses:
        clauses = [("any",)]
    elif star and len(plain) == 31 and len(clauses) == 1:
        clauses = [("any",)]
    return tuple(clauses), clauses != [("any",)]


def _parse_quartz_dow(field, field_index, offset):
    if field == "?":
        return (("any",),), False
    if len(field) > MAX_FIELD_LEN:
        raise WPError("field_too_long", "field too long",
                      field_index=field_index, position=offset)
    items = field.split(",")
    if len(items) > MAX_LIST_ITEMS:
        raise WPError("too_many_list_items", "too many list items",
                      field_index=field_index, position=offset)
    clauses = []
    plain = set()
    pos = offset
    for item in items:
        upper = item.upper()
        if upper == "L":
            plain.add(6)  # Quartz: L alone in day-of-week is Saturday (7).
        elif re.fullmatch(r"([A-Z]{3}|\d{1,2})L", upper):
            raw = _parse_atom(upper[:-1], 1, 7, QUARTZ_DOW_NAMES,
                              field_index, pos)
            clauses.append(("last_of_month", raw - 1))
        elif re.fullmatch(r"([A-Z]{3}|\d{1,2})#(\d{1,2})", upper):
            head, _, tail = upper.partition("#")
            raw = _parse_atom(head, 1, 7, QUARTZ_DOW_NAMES, field_index, pos)
            nth = int(tail)
            if nth < 1 or nth > 5:
                raise WPError("value_out_of_range",
                              "# ordinal %d out of range 1-5" % nth,
                              field_index=field_index,
                              position=pos + len(head) + 1)
            clauses.append(("nth_of_month", raw - 1, nth))
        elif "?" in item:
            raise WPError("misplaced_question_mark",
                          "'?' must be the whole field",
                          field_index=field_index, position=pos)
        elif any(ch in upper for ch in "LW#"):
            raise WPError("invalid_construct",
                          "invalid day-of-week construct %r" % item,
                          field_index=field_index, position=pos)
        else:
            if item.startswith("*") and len(items) > 1:
                raise WPError("star_in_list", "'*' must not be in a list",
                              field_index=field_index, position=pos)
            raw_set = _parse_item_set(item, 1, 7, QUARTZ_DOW_NAMES,
                                      field_index, pos)
            plain |= {v - 1 for v in raw_set}
        pos += len(item) + 1
    if plain:
        clauses.insert(0, ("set", frozenset(plain)))
    star = field == "*" or field.startswith("*/")
    if star and len(plain) == 7 and len(clauses) == 1:
        clauses = [("any",)]
    return tuple(clauses), clauses != [("any",)]


def parse_quartz(expr):
    _check_expression(expr)
    fields = _split_fields(expr)
    _require_field_count(fields, (6, 7), "quartz")
    seconds, _ = _parse_set_field(fields[0][0], 0, 59, None, 0, fields[0][1])
    minutes, _ = _parse_set_field(fields[1][0], 0, 59, None, 1, fields[1][1])
    hours, _ = _parse_set_field(fields[2][0], 0, 23, None, 2, fields[2][1])
    dom_clauses, dom_restricted = _parse_quartz_dom(fields[3][0], 3, fields[3][1])
    months, _ = _parse_set_field(fields[4][0], 1, 12, MONTH_NAMES, 4, fields[4][1])
    dow_clauses, dow_restricted = _parse_quartz_dow(fields[5][0], 5, fields[5][1])
    if fields[3][0] == "?" and fields[5][0] == "?":
        raise WPError(
            "both_day_fields_question_mark",
            "day-of-month and day-of-week must not both be '?'",
            field_index=5, position=fields[5][1],
        )
    if dom_restricted and dow_restricted:
        raise WPError(
            "quartz_both_day_fields_restricted",
            "Quartz cannot restrict both day-of-month and day-of-week; "
            "use '?' in one of them",
            field_index=5, position=fields[5][1],
        )
    years = None
    if len(fields) == 7:
        year_values, year_star = _parse_set_field(
            fields[6][0], 1970, 2099, None, 6, fields[6][1])
        years = None if year_star and len(year_values) == 130 else year_values
    return Schedule(
        dialect="quartz",
        seconds=seconds, minutes=minutes, hours=hours, months=months,
        years=years,
        dom_clauses=dom_clauses, dom_restricted=dom_restricted,
        dow_clauses=dow_clauses, dow_restricted=dow_restricted,
        semantics="quartz",
    )


# --------------------------------------------------------------------------
# systemd OnCalendar subset
# --------------------------------------------------------------------------

def _parse_systemd_weekdays(field, field_index, offset):
    items = field.split(",")
    if len(items) > MAX_LIST_ITEMS:
        raise WPError("too_many_list_items", "too many list items",
                      field_index=field_index, position=offset)
    values = set()
    pos = offset
    for item in items:
        if ".." in item:
            pieces = item.split("..")
            if len(pieces) != 2:
                raise WPError("invalid_range", "invalid weekday range %r" % item,
                              field_index=field_index, position=pos)
            start = _parse_atom(pieces[0], 0, 6, SYSTEMD_WEEKDAYS,
                                field_index, pos)
            end = _parse_atom(pieces[1], 0, 6, SYSTEMD_WEEKDAYS,
                              field_index, pos + len(pieces[0]) + 2)
            # systemd weekday order is Mon..Sun for ranges.
            order = [1, 2, 3, 4, 5, 6, 0]
            si, ei = order.index(start), order.index(end)
            if si > ei:
                raise WPError("inverted_range",
                              "weekday range %r is inverted" % item,
                              field_index=field_index, position=pos)
            values |= set(order[si:ei + 1])
        else:
            values.add(_parse_atom(item, 0, 6, SYSTEMD_WEEKDAYS,
                                   field_index, pos))
        pos += len(item) + 1
    return frozenset(values)


def parse_systemd(expr):
    _check_expression(expr)
    text = expr.strip()
    alias = text.lower()
    if alias.startswith("@"):
        alias = alias[1:]
    if alias in SYSTEMD_ALIASES:
        text = SYSTEMD_ALIASES[alias]
    fields = _split_fields(text)
    if len(fields) > 3:
        extra, extra_off = fields[3]
        raise Refusal(
            "systemd_timezone_suffix_outside_subset",
            "trailing token %r (e.g. a timezone suffix) is outside the "
            "documented systemd subset" % extra,
            field_index=3, position=extra_off,
        )
    weekday_values = None
    years = None
    months = frozenset(range(1, 13))
    dom_clauses = (("any",),)
    dom_restricted = False
    hours = frozenset({0})
    minutes = frozenset({0})
    seconds = frozenset({0})
    stage = 0  # 0 weekday, 1 date, 2 time
    for index, (field, offset) in enumerate(fields):
        if len(field) > MAX_FIELD_LEN:
            raise WPError("field_too_long", "field too long",
                          field_index=index, position=offset)
        if "~" in field:
            raise Refusal(
                "systemd_tilde_outside_subset",
                "the '~' last-day construct is outside the documented "
                "systemd subset",
                field_index=index, position=offset + field.index("~"),
            )
        if field[0].isalpha() and "/" in field:
            raise Refusal(
                "systemd_timezone_suffix_outside_subset",
                "trailing token %r (e.g. a timezone suffix) is outside "
                "the documented systemd subset" % field,
                field_index=index, position=offset,
            )
        if ":" in field:
            kind = 2
        elif field[0].isalpha():
            kind = 0
        elif "-" in field or field == "*":
            kind = 1
        else:
            raise WPError("invalid_systemd_field",
                          "unrecognized systemd field %r" % field,
                          field_index=index, position=offset)
        if kind < stage:
            raise WPError("systemd_field_out_of_order",
                          "systemd fields must be [weekday] [date] [time]",
                          field_index=index, position=offset)
        stage = kind + 1
        if kind == 0:
            weekday_values = _parse_systemd_weekdays(field, index, offset)
        elif kind == 1:
            parts = field.split("-")
            if len(parts) == 2:
                year_part, month_part, dom_part = "*", parts[0], parts[1]
                part_offsets = [offset, offset, offset + len(parts[0]) + 1]
            elif len(parts) == 3:
                year_part, month_part, dom_part = parts
                part_offsets = [
                    offset,
                    offset + len(parts[0]) + 1,
                    offset + len(parts[0]) + len(parts[1]) + 2,
                ]
            elif field == "*":
                year_part = month_part = dom_part = "*"
                part_offsets = [offset] * 3
            else:
                raise WPError("invalid_systemd_date",
                              "date must be YYYY-MM-DD or MM-DD",
                              field_index=index, position=offset)
            year_values, year_star = _parse_set_field(
                year_part, 1970, 2199, None, index, part_offsets[0],
                range_sep="..")
            years = None if year_star and len(year_values) == 230 else year_values
            months, _ = _parse_set_field(
                month_part, 1, 12, None, index, part_offsets[1],
                range_sep="..")
            dom_values, dom_star = _parse_set_field(
                dom_part, 1, 31, None, index, part_offsets[2],
                range_sep="..")
            dom_restricted = not (dom_star and len(dom_values) == 31)
            dom_clauses = (("any",),) if dom_star and len(dom_values) == 31 \
                else (("set", dom_values),)
        else:
            parts = field.split(":")
            if len(parts) not in (2, 3):
                raise WPError("invalid_systemd_time",
                              "time must be HH:MM or HH:MM:SS",
                              field_index=index, position=offset)
            offsets = [offset]
            for part in parts[:-1]:
                offsets.append(offsets[-1] + len(part) + 1)
            hours, _ = _parse_set_field(parts[0], 0, 23, None, index,
                                        offsets[0], range_sep="..")
            minutes, _ = _parse_set_field(parts[1], 0, 59, None, index,
                                          offsets[1], range_sep="..")
            if len(parts) == 3:
                seconds, _ = _parse_set_field(parts[2], 0, 59, None, index,
                                              offsets[2], range_sep="..")
    if weekday_values is None or len(weekday_values) == 7:
        dow_clauses, dow_restricted = (("any",),), False
    else:
        dow_clauses = (("set", weekday_values),)
        dow_restricted = True
    return Schedule(
        dialect="systemd",
        seconds=seconds, minutes=minutes, hours=hours, months=months,
        years=years,
        dom_clauses=dom_clauses, dom_restricted=dom_restricted,
        dow_clauses=dow_clauses, dow_restricted=dow_restricted,
        semantics="systemd-and",
    )


PARSERS = {"posix": parse_posix, "quartz": parse_quartz,
           "systemd": parse_systemd}


def parse_expression(dialect, expr):
    if dialect not in PARSERS:
        raise UsageError("unknown_dialect",
                         "dialect must be one of %s" % ", ".join(DIALECTS))
    return PARSERS[dialect](expr)


# --------------------------------------------------------------------------
# Occurrence generation with explicit DST policies
# --------------------------------------------------------------------------

def load_timezone(name):
    if not isinstance(name, str) or not name or len(name) > 128 \
            or any(ord(c) < 0x20 for c in name):
        raise WPError("unknown_timezone", "invalid timezone name %r" % (name,))
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise WPError("unknown_timezone", "unknown IANA timezone %r" % name)


def _wall_candidates(naive, tz):
    """Map a naive wall time to real instants.

    Returns (kind, [(utc_datetime, label), ...]) where kind is
    "normal", "overlap" (two real instants) or "gap" (none).
    """
    offset0 = naive.replace(tzinfo=tz, fold=0).utcoffset()
    offset1 = naive.replace(tzinfo=tz, fold=1).utcoffset()
    if offset0 == offset1:
        # Unambiguous wall time: no gap or overlap is possible.
        utc = (naive - offset0).replace(tzinfo=timezone.utc)
        return "normal", [(utc, "normal")]
    found = []
    for fold in (0, 1):
        aware = naive.replace(tzinfo=tz, fold=fold)
        utc = aware.astimezone(timezone.utc)
        back = utc.astimezone(tz).replace(tzinfo=None)
        if back == naive and utc not in [u for u, _ in found]:
            found.append((utc, fold))
    if len(found) == 2:
        found.sort()
        return "overlap", [(found[0][0], "overlap_first"),
                           (found[1][0], "overlap_second")]
    if len(found) == 1:
        return "normal", [(found[0][0], "normal")]
    return "gap", []


def _gap_size(naive, tz):
    before = naive.replace(tzinfo=tz, fold=0).utcoffset()
    after = naive.replace(tzinfo=tz, fold=1).utcoffset()
    return after - before


def _map_wall(naive, tz, gap_policy, overlap_policy):
    kind, candidates = _wall_candidates(naive, tz)
    if kind == "normal":
        return candidates
    if kind == "overlap":
        if overlap_policy == "first":
            return candidates[:1]
        if overlap_policy == "second":
            return candidates[1:]
        return candidates
    # Gap: the wall time does not exist.
    if gap_policy == "skip":
        return []
    size = _gap_size(naive, tz)
    if size <= timedelta(0):
        size = timedelta(hours=1)
    if gap_policy == "shift-forward":
        shifted = naive + size
        label = "gap_shift_forward"
    else:
        shifted = naive - size
        label = "gap_shift_backward"
    _, shifted_candidates = _wall_candidates(shifted, tz)
    return [(utc, label) for utc, _ in shifted_candidates[:1]]


def _iter_occurrences(schedule, tz, start_utc, end_utc,
                      gap_policy, overlap_policy, limit,
                      stop_after_count=None):
    """Occurrences with start_utc < instant <= end_utc, sorted, deduped."""
    times = sorted(
        (h, m, s) for h in schedule.hours for m in schedule.minutes
        for s in schedule.seconds
    )
    first_day = start_utc.astimezone(tz).date() - timedelta(days=3)
    last_day = end_utc.astimezone(tz).date() + timedelta(days=3)
    found = {}
    day = first_day
    while day <= last_day:
        if date_matches(schedule, day):
            for hour, minute, second in times:
                naive = datetime(day.year, day.month, day.day,
                                 hour, minute, second)
                for utc, label in _map_wall(naive, tz, gap_policy,
                                            overlap_policy):
                    if start_utc < utc <= end_utc and utc not in found:
                        found[utc] = label
                        if stop_after_count is None and len(found) > limit:
                            raise Refusal(
                                "horizon_too_dense",
                                "occurrence count exceeds cap %d" % limit,
                            )
        if stop_after_count is not None and len(found) >= stop_after_count:
            nth = sorted(found)[stop_after_count - 1]
            # Future wall days can shift back at most ~a day (the
            # largest known gap); three days of margin is ample.
            if day > nth.astimezone(tz).date() + timedelta(days=3):
                break
        day += timedelta(days=1)
    return [(utc, found[utc]) for utc in sorted(found)]


def _validate_policies(gap_policy, overlap_policy):
    if gap_policy not in GAP_POLICIES:
        raise UsageError("unknown_gap_policy",
                         "gap policy must be one of %s" % ", ".join(GAP_POLICIES))
    if overlap_policy not in OVERLAP_POLICIES:
        raise UsageError(
            "unknown_overlap_policy",
            "overlap policy must be one of %s" % ", ".join(OVERLAP_POLICIES))


def next_occurrences(schedule, tz_name, after, count,
                     gap_policy="skip", overlap_policy="first"):
    _validate_policies(gap_policy, overlap_policy)
    if count < 1 or count > MAX_COUNT:
        raise UsageError("count_out_of_range",
                         "count must be between 1 and %d" % MAX_COUNT)
    tz = load_timezone(tz_name)
    if after.tzinfo is None:
        after = after.replace(tzinfo=timezone.utc)
    after_utc = after.astimezone(timezone.utc)
    end = after_utc + timedelta(days=366 * SEARCH_YEARS)
    occurrences = _iter_occurrences(
        schedule, tz, after_utc, end, gap_policy, overlap_policy,
        limit=MAX_EQUIV_OCCURRENCES, stop_after_count=count)
    if len(occurrences) >= count:
        return occurrences[:count], tz
    raise Refusal(
        "no_occurrence_within_horizon",
        "fewer than %d occurrences within %d years after %s"
        % (count, SEARCH_YEARS, after_utc.isoformat()),
    )


def occurrences_between(schedule, tz_name, start, days,
                        gap_policy="skip", overlap_policy="both"):
    _validate_policies(gap_policy, overlap_policy)
    if days < 1 or days > MAX_HORIZON_DAYS:
        raise UsageError("horizon_out_of_range",
                         "horizon days must be between 1 and %d"
                         % MAX_HORIZON_DAYS)
    tz = load_timezone(tz_name)
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    start_utc = start.astimezone(timezone.utc)
    end_utc = start_utc + timedelta(days=days)
    occurrences = _iter_occurrences(
        schedule, tz, start_utc, end_utc, gap_policy, overlap_policy,
        limit=MAX_EQUIV_OCCURRENCES)
    return occurrences, tz, start_utc, end_utc


def equivalence(schedule_a, schedule_b, tz_name, start, days,
                gap_policy="skip", overlap_policy="both"):
    occ_a, tz, start_utc, end_utc = occurrences_between(
        schedule_a, tz_name, start, days, gap_policy, overlap_policy)
    occ_b, _, _, _ = occurrences_between(
        schedule_b, tz_name, start, days, gap_policy, overlap_policy)
    set_a = {utc for utc, _ in occ_a}
    set_b = {utc for utc, _ in occ_b}
    divergence = sorted(set_a ^ set_b)
    return {
        "equivalent": not divergence,
        "timezone": tz_name,
        "gap_policy": gap_policy,
        "overlap_policy": overlap_policy,
        "horizon_start_utc": _iso_utc(start_utc),
        "horizon_end_utc": _iso_utc(end_utc),
        "horizon_days": days,
        "occurrences_a": len(set_a),
        "occurrences_b": len(set_b),
        "first_divergence_utc": _iso_utc(divergence[0]) if divergence else None,
        "divergence_in": (
            None if not divergence
            else "a" if divergence[0] in set_a else "b"
        ),
    }


def _iso_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def occurrence_dict(utc, label, tz):
    local = utc.astimezone(tz)
    offset = local.utcoffset()
    total_minutes = int(offset.total_seconds()) // 60
    sign = "+" if total_minutes >= 0 else "-"
    total_minutes = abs(total_minutes)
    return {
        "utc": _iso_utc(utc),
        "local": local.strftime("%Y-%m-%dT%H:%M:%S"),
        "utc_offset": "%s%02d:%02d" % (sign, total_minutes // 60,
                                       total_minutes % 60),
        "kind": label,
    }


# --------------------------------------------------------------------------
# Conversion: exact or coded refusal, never a silent semantic change
# --------------------------------------------------------------------------

def _compress(values, full_lo, full_hi, pad=0, range_sep="-", labels=None):
    values = sorted(values)
    if values == list(range(full_lo, full_hi + 1)):
        return "*"

    def fmt(v):
        if labels is not None:
            return labels[v]
        return str(v).zfill(pad) if pad else str(v)

    parts = []
    start = prev = values[0]
    for value in values[1:] + [None]:
        if value is not None and value == prev + 1:
            prev = value
            continue
        if start == prev:
            parts.append(fmt(start))
        elif prev == start + 1:
            parts.append(fmt(start) + "," + fmt(prev))
        else:
            parts.append(fmt(start) + range_sep + fmt(prev))
        if value is not None:
            start = prev = value
    return ",".join(parts)


def _special_constructs(schedule):
    """Map construct name -> refusal-code stem for non-plain day clauses."""
    found = []
    for clause in schedule.dom_clauses:
        if clause[0] == "last_day":
            found.append("last_day_of_month_L" if clause[1] == 0
                         else "last_day_offset_L_minus_n")
        elif clause[0] == "last_weekday":
            found.append("last_weekday_LW")
        elif clause[0] == "nearest_weekday":
            found.append("nearest_weekday_nW")
    for clause in schedule.dow_clauses:
        if clause[0] == "last_of_month":
            found.append("last_weekday_of_month_xL")
        elif clause[0] == "nth_of_month":
            found.append("nth_weekday_of_month_x_hash_n")
    return found


def _plain_set(clauses):
    """The single plain set of a clause tuple, or None if special/any."""
    if len(clauses) == 1 and clauses[0][0] == "set":
        return clauses[0][1]
    return None


def _dom_full(schedule):
    values = _plain_set(schedule.dom_clauses)
    return values is not None and len(values) == 31


def _dow_full(schedule):
    values = _plain_set(schedule.dow_clauses)
    return values is not None and len(values) == 7


def _check_day_semantics(schedule, target):
    """Refuse when the source day semantics cannot be represented.

    Returns (dom_restricted, dow_restricted) to use in the target after
    dropping a fully-covering side, which is exact under OR and AND.
    """
    dom_r, dow_r = schedule.dom_restricted, schedule.dow_restricted
    if not (dom_r and dow_r):
        return dom_r, dow_r
    if schedule.dialect == target:
        return dom_r, dow_r
    # Both sides restricted: exact only if one side covers everything.
    # Under AND that collapses to the other side; under POSIX OR a
    # fully-covering side makes every day match.
    or_semantics = schedule.semantics == "posix-or" \
        and not schedule.dom_star and not schedule.dow_star
    if _dom_full(schedule) or _dow_full(schedule):
        if or_semantics:
            return False, False
        if _dom_full(schedule):
            return False, dow_r
        return dom_r, False
    if schedule.semantics == "posix-or" and (schedule.dom_star
                                             or schedule.dow_star):
        raise Refusal(
            "posix_star_step_and_dom_dow_unrepresentable_in_%s" % target,
            "POSIX star-step day field combined with a restricted other "
            "day field (AND semantics) cannot be represented exactly "
            "in %s" % target,
        )
    if schedule.semantics == "posix-or":
        raise Refusal(
            "posix_dom_dow_or_unrepresentable_in_%s" % target,
            "POSIX day-of-month/day-of-week OR semantics with both fields "
            "restricted cannot be represented exactly in %s" % target,
        )
    raise Refusal(
        "systemd_and_dom_dow_unrepresentable_in_%s" % target,
        "systemd AND semantics with both weekday and day-of-month "
        "restricted cannot be represented exactly in %s" % target,
    )


def _dom_field_quartz(schedule, restricted):
    if not restricted:
        return "?"
    parts = []
    for clause in schedule.dom_clauses:
        if clause[0] == "any":
            parts.append("*")
        elif clause[0] == "set":
            parts.append(_compress(clause[1], 1, 31))
        elif clause[0] == "last_day":
            parts.append("L" if clause[1] == 0 else "L-%d" % clause[1])
        elif clause[0] == "last_weekday":
            parts.append("LW")
        elif clause[0] == "nearest_weekday":
            parts.append("%dW" % clause[1])
    return ",".join(parts)


def _dow_field_quartz(schedule, restricted):
    if not restricted:
        return "?"
    parts = []
    for clause in schedule.dow_clauses:
        if clause[0] == "any":
            parts.append("*")
        elif clause[0] == "set":
            parts.append(_compress({v + 1 for v in clause[1]}, 1, 7))
        elif clause[0] == "last_of_month":
            parts.append("%sL" % DOW_LABELS[clause[1]])
        elif clause[0] == "nth_of_month":
            parts.append("%s#%d" % (DOW_LABELS[clause[1]], clause[2]))
    return ",".join(parts)


def _posix_day_field(clauses, star, lo, hi):
    """Re-emit a POSIX day field preserving star/OR semantics exactly."""
    if clauses == (("any",),):
        return "*"
    values = _plain_set(clauses)
    if star:
        for step in range(1, hi - lo + 2):
            if values == frozenset(range(lo, hi + 1, step)):
                return "*/%d" % step
        raise Refusal("posix_star_step_unrepresentable_in_posix",
                      "star-step day field cannot be re-emitted exactly")
    if len(values) == hi - lo + 1:
        return "%d-%d" % (lo, hi)  # explicit full range keeps OR semantics
    return _compress(values, lo, hi)


def convert(schedule, target):
    if target not in DIALECTS:
        raise UsageError("unknown_dialect",
                         "dialect must be one of %s" % ", ".join(DIALECTS))
    source = schedule.dialect
    specials = _special_constructs(schedule)
    if target in ("posix", "systemd") and specials:
        construct = specials[0]
        raise Refusal(
            "%s_unrepresentable_in_%s" % (construct, target),
            "construct %s cannot be represented exactly in %s"
            % (construct, target),
        )
    if target == "posix":
        if schedule.seconds != frozenset({0}):
            raise Refusal(
                "seconds_unrepresentable_in_posix",
                "POSIX cron has no seconds field; seconds %s cannot be "
                "represented" % sorted(schedule.seconds),
            )
        if schedule.years is not None:
            raise Refusal(
                "year_unrepresentable_in_posix",
                "POSIX cron has no year field; years %s cannot be "
                "represented" % sorted(schedule.years),
            )
    if target == "quartz" and schedule.years is not None and \
            (min(schedule.years) < 1970 or max(schedule.years) > 2099):
        raise Refusal(
            "year_unrepresentable_in_quartz",
            "Quartz years are limited to 1970-2099; years %s cannot be "
            "represented" % sorted(schedule.years),
        )
    dom_r, dow_r = _check_day_semantics(schedule, target)

    if target == "posix":
        if source == "posix":
            dom = _posix_day_field(schedule.dom_clauses, schedule.dom_star,
                                   1, 31)
            dow = _posix_day_field(schedule.dow_clauses, schedule.dow_star,
                                   0, 6)
        else:
            dom = _compress(_plain_set(schedule.dom_clauses), 1, 31) \
                if dom_r else "*"
            dow = _compress(_plain_set(schedule.dow_clauses), 0, 6) \
                if dow_r else "*"
        return "%s %s %s %s %s" % (
            _compress(schedule.minutes, 0, 59),
            _compress(schedule.hours, 0, 23),
            dom,
            _compress(schedule.months, 1, 12),
            dow,
        )
    if target == "quartz":
        if not dom_r and not dow_r:
            dom_field, dow_field = "*", "?"
        else:
            dom_field = _dom_field_quartz(schedule, dom_r)
            dow_field = _dow_field_quartz(schedule, dow_r)
        fields = [
            _compress(schedule.seconds, 0, 59),
            _compress(schedule.minutes, 0, 59),
            _compress(schedule.hours, 0, 23),
            dom_field,
            _compress(schedule.months, 1, 12),
            dow_field,
        ]
        if schedule.years is not None:
            fields.append(_compress(schedule.years, 1970, 2099))
        return " ".join(fields)
    # target == systemd
    parts = []
    if dow_r:
        dow_values = _plain_set(schedule.dow_clauses)
        # Emit in Mon..Sun order for readability; sets are exact either way.
        order = [1, 2, 3, 4, 5, 6, 0]
        parts.append(",".join(
            SYSTEMD_WEEKDAY_LABELS[v] for v in order if v in dow_values))
    year = "*" if schedule.years is None else _compress(
        schedule.years, 1970, 2199, range_sep="..")
    month = _compress(schedule.months, 1, 12, pad=2, range_sep="..")
    dom = _compress(_plain_set(schedule.dom_clauses), 1, 31, pad=2,
                    range_sep="..") if dom_r else "*"
    parts.append("%s-%s-%s" % (year, month, dom))
    parts.append("%s:%s:%s" % (
        _compress(schedule.hours, 0, 23, pad=2, range_sep=".."),
        _compress(schedule.minutes, 0, 59, pad=2, range_sep=".."),
        _compress(schedule.seconds, 0, 59, pad=2, range_sep=".."),
    ))
    return " ".join(parts)


# --------------------------------------------------------------------------
# Explanation
# --------------------------------------------------------------------------

def _describe_clauses(clauses, is_dow):
    texts = []
    for clause in clauses:
        kind = clause[0]
        if kind == "any":
            texts.append("every day" if not is_dow else "every weekday")
        elif kind == "set":
            if is_dow:
                texts.append(", ".join(DOW_LABELS[v]
                                       for v in sorted(clause[1])))
            else:
                texts.append("day(s) " + ", ".join(
                    str(v) for v in sorted(clause[1])))
        elif kind == "last_day":
            texts.append("last day of the month" if clause[1] == 0
                         else "%d day(s) before the last day" % clause[1])
        elif kind == "last_weekday":
            texts.append("last weekday (Mon-Fri) of the month")
        elif kind == "nearest_weekday":
            texts.append("weekday nearest to day %d" % clause[1])
        elif kind == "last_of_month":
            texts.append("last %s of the month" % DOW_LABELS[clause[1]])
        elif kind == "nth_of_month":
            texts.append("%s #%d of the month"
                         % (DOW_LABELS[clause[1]], clause[2]))
    return "; ".join(texts)


def explain(schedule):
    lines = [
        "dialect: %s" % schedule.dialect,
        "seconds: %s" % _compress(schedule.seconds, 0, 59),
        "minutes: %s" % _compress(schedule.minutes, 0, 59),
        "hours: %s" % _compress(schedule.hours, 0, 23),
        "day-of-month: %s" % _describe_clauses(schedule.dom_clauses, False),
        "months: %s" % _compress(schedule.months, 1, 12),
        "day-of-week: %s" % _describe_clauses(schedule.dow_clauses, True),
        "years: %s" % ("every year" if schedule.years is None
                       else _compress(schedule.years, 1970, 2199)),
    ]
    if schedule.semantics == "posix-or":
        if schedule.dom_restricted and schedule.dow_restricted \
                and not schedule.dom_star and not schedule.dow_star:
            lines.append(
                "day semantics: POSIX OR - a day matches when either "
                "day-of-month or day-of-week matches")
        else:
            lines.append(
                "day semantics: POSIX - one day field is unrestricted, "
                "so the restricted field decides")
    elif schedule.semantics == "quartz":
        lines.append(
            "day semantics: Quartz - exactly one day field is restricted "
            "('?' marks the unrestricted field)")
    else:
        lines.append(
            "day semantics: systemd AND - weekday and date must both match")
    return lines
