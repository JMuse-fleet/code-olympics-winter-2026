"""WhenProof command-line interface.

Subcommands: parse, next, convert, equiv, explain.
Exit codes: 0 ok, 2 parse error, 3 refusal, 4 usage error.
Output is human-readable by default and JSON with --json.
No tracebacks: every failure is a coded error.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from . import core
from .core import Refusal, UsageError, WPError

USAGE = """usage: python3 -m whenproof <command> [options] [expression]

commands:
  parse    --dialect D [--json] EXPRESSION
  explain  --dialect D [--json] EXPRESSION
  next     --dialect D [--tz ZONE] [--after ISO8601] [--count N]
           [--gap skip|shift-forward|shift-backward]
           [--overlap first|second|both] [--json] EXPRESSION
  convert  --from D --to D [--json] EXPRESSION
  equiv    --a-dialect D --a EXPRESSION --b-dialect D --b EXPRESSION
           [--tz ZONE] [--after ISO8601] [--days N]
           [--gap POLICY] [--overlap POLICY] [--json]

dialects: posix, quartz, systemd
exit codes: 0 ok, 2 parse error, 3 refusal, 4 usage error
"""

_VALUE_OPTIONS = {
    "--dialect", "--from", "--to", "--tz", "--after", "--count",
    "--gap", "--overlap", "--a-dialect", "--a", "--b-dialect", "--b",
    "--days",
}
_FLAG_OPTIONS = {"--json"}


def _check_argv_encoding(argv):
    """Reject non-UTF-8 argv (surrogateescape surrogates) at the boundary."""
    for arg in argv:
        for ch in arg:
            if 0xDC80 <= ord(ch) <= 0xDCFF:
                raise WPError(
                    "non_utf8_argument",
                    "command-line argument is not valid UTF-8",
                )


def _parse_options(args):
    options = {}
    positional = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _FLAG_OPTIONS:
            options[arg] = True
            i += 1
        elif arg in _VALUE_OPTIONS:
            if i + 1 >= len(args):
                raise UsageError("missing_option_value",
                                 "option %s needs a value" % arg)
            options[arg] = args[i + 1]
            i += 2
        elif arg.startswith("--"):
            raise UsageError("unknown_option", "unknown option %r" % arg)
        else:
            positional.append(arg)
            i += 1
    return options, positional


def _require(options, name):
    if name not in options:
        raise UsageError("missing_option", "option %s is required" % name)
    return options[name]


def _one_expression(positional):
    if len(positional) != 1:
        raise UsageError(
            "wrong_argument_count",
            "expected exactly one expression argument, got %d"
            % len(positional),
        )
    return positional[0]


def _parse_after(text):
    if text is None:
        return datetime(2026, 1, 1, tzinfo=timezone.utc)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise UsageError("invalid_after",
                         "--after must be ISO 8601, got %r" % text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _parse_int_option(options, name, default):
    text = options.get(name)
    if text is None:
        return default
    try:
        return int(text, 10)
    except ValueError:
        raise UsageError("invalid_integer",
                         "%s must be an integer, got %r" % (name, text))


def _emit(payload, human_lines, as_json):
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write("\n".join(human_lines) + "\n")


def _cmd_parse(options, positional):
    dialect = _require(options, "--dialect")
    expr = _one_expression(positional)
    schedule = core.parse_expression(dialect, expr)
    payload = {"expression": expr, "schedule": schedule.normalized()}
    human = ["expression: %s" % expr] + core.explain(schedule)
    _emit(payload, human, options.get("--json"))
    return 0


def _cmd_explain(options, positional):
    dialect = _require(options, "--dialect")
    expr = _one_expression(positional)
    schedule = core.parse_expression(dialect, expr)
    lines = core.explain(schedule)
    payload = {"expression": expr, "explanation": lines,
               "schedule": schedule.normalized()}
    _emit(payload, lines, options.get("--json"))
    return 0


def _cmd_next(options, positional):
    dialect = _require(options, "--dialect")
    expr = _one_expression(positional)
    schedule = core.parse_expression(dialect, expr)
    tz_name = options.get("--tz", "UTC")
    after = _parse_after(options.get("--after"))
    count = _parse_int_option(options, "--count", 5)
    gap = options.get("--gap", "skip")
    overlap = options.get("--overlap", "first")
    occurrences, tz = core.next_occurrences(
        schedule, tz_name, after, count, gap, overlap)
    rendered = [core.occurrence_dict(utc, label, tz)
                for utc, label in occurrences]
    payload = {
        "expression": expr,
        "dialect": dialect,
        "timezone": tz_name,
        "gap_policy": gap,
        "overlap_policy": overlap,
        "after_utc": core._iso_utc(after.astimezone(timezone.utc)),
        "occurrences": rendered,
    }
    human = [
        "expression: %s (%s)" % (expr, dialect),
        "timezone: %s" % tz_name,
        "gap policy: %s" % gap,
        "overlap policy: %s" % overlap,
    ]
    for item in rendered:
        human.append("%s  %s %s  %s" % (
            item["utc"], item["local"], item["utc_offset"], item["kind"]))
    _emit(payload, human, options.get("--json"))
    return 0


def _cmd_convert(options, positional):
    source = _require(options, "--from")
    target = _require(options, "--to")
    expr = _one_expression(positional)
    schedule = core.parse_expression(source, expr)
    converted = core.convert(schedule, target)
    payload = {
        "expression": expr,
        "from": source,
        "to": target,
        "converted": converted,
        "exact": True,
    }
    human = ["%s: %s" % (source, expr), "%s: %s" % (target, converted)]
    _emit(payload, human, options.get("--json"))
    return 0


def _cmd_equiv(options, positional):
    if positional:
        raise UsageError("wrong_argument_count",
                         "equiv takes no positional arguments")
    a_dialect = _require(options, "--a-dialect")
    a_expr = _require(options, "--a")
    b_dialect = _require(options, "--b-dialect")
    b_expr = _require(options, "--b")
    schedule_a = core.parse_expression(a_dialect, a_expr)
    schedule_b = core.parse_expression(b_dialect, b_expr)
    result = core.equivalence(
        schedule_a, schedule_b,
        options.get("--tz", "UTC"),
        _parse_after(options.get("--after")),
        _parse_int_option(options, "--days", 366),
        options.get("--gap", "skip"),
        options.get("--overlap", "both"),
    )
    payload = dict(result)
    payload["a"] = {"dialect": a_dialect, "expression": a_expr}
    payload["b"] = {"dialect": b_dialect, "expression": b_expr}
    human = [
        "a: %s (%s)" % (a_expr, a_dialect),
        "b: %s (%s)" % (b_expr, b_dialect),
        "timezone: %s" % result["timezone"],
        "gap policy: %s" % result["gap_policy"],
        "overlap policy: %s" % result["overlap_policy"],
        "horizon: %s to %s (%d days)" % (
            result["horizon_start_utc"], result["horizon_end_utc"],
            result["horizon_days"]),
        "occurrences: a=%d b=%d" % (result["occurrences_a"],
                                    result["occurrences_b"]),
        "equivalent: %s" % ("yes" if result["equivalent"] else "no"),
    ]
    if result["first_divergence_utc"]:
        human.append("first divergence: %s (only in %s)" % (
            result["first_divergence_utc"], result["divergence_in"]))
    _emit(payload, human, options.get("--json"))
    return 0


_COMMANDS = {
    "parse": _cmd_parse,
    "explain": _cmd_explain,
    "next": _cmd_next,
    "convert": _cmd_convert,
    "equiv": _cmd_equiv,
}


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    as_json = "--json" in argv
    try:
        _check_argv_encoding(argv)
        if not argv or argv[0] in ("-h", "--help", "help"):
            if argv and argv[0] in ("-h", "--help", "help"):
                sys.stdout.write(USAGE)
                return 0
            raise UsageError("missing_command", "no command given")
        command = argv[0]
        if command not in _COMMANDS:
            raise UsageError("unknown_command",
                             "unknown command %r" % command)
        options, positional = _parse_options(argv[1:])
        return _COMMANDS[command](options, positional)
    except WPError as error:
        if as_json:
            sys.stderr.write(
                json.dumps(error.as_dict(), indent=2, sort_keys=True) + "\n")
        else:
            location = ""
            if error.field_index is not None:
                location += " field %d" % error.field_index
            if error.position is not None:
                location += " position %d" % error.position
            sys.stderr.write("error %s%s: %s\n"
                             % (error.code, location, error.message))
        return error.exit_code
    except BrokenPipeError:
        return 0
    except Exception as error:  # zero tracebacks, ever
        wrapped = WPError("internal_error",
                          "unexpected failure: %s" % type(error).__name__)
        if as_json:
            sys.stderr.write(
                json.dumps(wrapped.as_dict(), indent=2, sort_keys=True) + "\n")
        else:
            sys.stderr.write("error internal_error: %s\n" % wrapped.message)
        return 2


if __name__ == "__main__":
    sys.exit(main())
