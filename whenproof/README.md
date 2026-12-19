# WhenProof

WhenProof is a cron-dialect parser, converter and occurrence prover.
It parses POSIX cron, Quartz cron and a documented subset of systemd
`OnCalendar` expressions, computes next occurrences in a named IANA
timezone under explicit DST policies, converts between dialects
exactly or refuses with a coded reason, and proves (or refutes)
equivalence of two expressions over a bounded horizon by comparing
occurrence sets.

Python standard library only (`zoneinfo` for timezones). No network.
Deterministic output.

## Install and run from a clean checkout

No installation step and no third-party packages are required.
Python 3.9 or newer with IANA timezone data available to `zoneinfo`
is enough.

```sh
cd whenproof-checkout
python3 -m whenproof --help
python3 -m unittest discover
```

The last command runs the full test suite from the checkout root.

## Worked examples

Next occurrences across the America/New_York spring-forward gap, with
the gap policy stated in the output:

```sh
$ python3 -m whenproof next --dialect posix --tz America/New_York --after 2026-03-07T00:00:00Z --count 3 --gap shift-forward '30 2 * * *'
expression: 30 2 * * * (posix)
timezone: America/New_York
gap policy: shift-forward
overlap policy: first
2026-03-07T07:30:00Z  2026-03-07T02:30:00 -05:00  normal
2026-03-08T07:30:00Z  2026-03-08T03:30:00 -04:00  gap_shift_forward
2026-03-09T06:30:00Z  2026-03-09T02:30:00 -04:00  normal
```

Exact conversion between dialects:

```sh
$ python3 -m whenproof convert --from quartz --to systemd '0 30 4 1,15 * ?'
quartz: 0 30 4 1,15 * ?
systemd: *-*-01,15 04:30:00
```

Explanation of a Quartz nth-weekday construct:

```sh
$ python3 -m whenproof explain --dialect quartz '0 0 12 ? * 6#3'
dialect: quartz
seconds: 0
minutes: 0
hours: 12
day-of-month: every day
months: *
day-of-week: FRI #3 of the month
years: every year
day semantics: Quartz - exactly one day field is restricted ('?' marks the unrestricted field)
```

Equivalence proof over a bounded horizon:

```sh
$ python3 -m whenproof equiv --a-dialect posix --a '0 12 * * MON' --b-dialect systemd --b 'Mon *-*-* 12:00:00' --tz Europe/Berlin --days 90
a: 0 12 * * MON (posix)
b: Mon *-*-* 12:00:00 (systemd)
timezone: Europe/Berlin
gap policy: skip
overlap policy: both
horizon: 2026-01-01T00:00:00Z to 2026-04-01T00:00:00Z (90 days)
occurrences: a=13 b=13
equivalent: yes
```

Machine-readable parse output with `--json`:

```sh
$ python3 -m whenproof parse --dialect systemd --json 'Mon..Fri *-*-* 09:30:00'
{
  "expression": "Mon..Fri *-*-* 09:30:00",
  "schedule": {
    "day_of_month": {
      "clauses": [
        {
          "kind": "any"
        }
      ],
      "restricted": false,
      "star": false
    },
    "day_of_week": {
      "clauses": [
        {
          "kind": "set",
          "values": [
            1,
            2,
            3,
            4,
            5
          ]
        }
      ],
      "restricted": true,
      "star": false
    },
    "day_semantics": "systemd-and",
    "dialect": "systemd",
    "hours": [
      9
    ],
    "minutes": [
      30
    ],
    "months": [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9,
      10,
      11,
      12
    ],
    "seconds": [
      0
    ],
    "years": null
  }
}
```

Every subcommand (`parse`, `next`, `convert`, `equiv`, `explain`)
accepts `--json` for machine-readable output and otherwise prints
human-readable output. Exit codes are `0` ok, `2` parse error,
`3` refusal and `4` usage error. Errors are coded and carry the
field index and character position where applicable; the CLI never
prints a traceback.

## Dialect coverage

| Feature | POSIX | Quartz | systemd subset |
| --- | --- | --- | --- |
| Fields | minute hour day-of-month month day-of-week | second minute hour day-of-month month day-of-week [year] | [weekday] [date] [time] |
| Lists, ranges, steps | `1,15`, `9-17`, `*/15`, `5/20` | same | `01,15`, `09..17`, `*/2` |
| Names | `JAN`..`DEC`, `SUN`..`SAT` | `JAN`..`DEC`, `SUN`..`SAT` | `Mon`..`Sun`, full names, `Mon..Fri` |
| Day-of-week numbering | 0 and 7 are Sunday | 1 is Sunday .. 7 is Saturday | weekday names only |
| `?` (no specific value) | no | yes, one day field | n/a |
| `L`, `LW`, `L-n`, `nW` | no | yes | no (refused) |
| `xL`, `x#n` | no | yes | no (refused) |
| Seconds | no (always :00) | yes | yes (`HH:MM:SS`) |
| Year | no | yes, 1970-2099 | yes, 1970-2199 |
| Day semantics | Vixie OR when both day fields are restricted and neither begins with `*`; otherwise AND | exactly one day field restricted (`?` marks the other) | AND: weekday and date must both match |

### The systemd subset, precisely

Supported: an optional weekday list (`Mon`, `Mon,Wed,Fri`,
`Mon..Fri`, full names such as `Monday`), an optional date
(`YYYY-MM-DD` or `MM-DD`, each component `*`, a value, a comma list,
a `..` range or a `/` step), an optional time (`HH:MM` or
`HH:MM:SS`, same component forms), and the aliases `minutely`,
`hourly`, `daily`, `weekly`, `monthly`, `yearly`, `annually`,
`quarterly` and `semiannually` (with or without a leading `@`).
Omitted date means every day; omitted time means midnight.
Outside the subset and refused with a code: the `~` last-day
construct (`systemd_tilde_outside_subset`) and a trailing timezone
suffix (`systemd_timezone_suffix_outside_subset`). Occurrence
timezones are chosen with `--tz` instead.

### Hostile input

Expressions are capped at 512 characters, fields at 128 characters
and lists at 64 items. Out-of-range values, inverted ranges, zero
steps, unknown names and control characters are rejected with coded
errors naming the field index and character position. There is no
`eval` anywhere. Non-UTF-8 command-line arguments are rejected at
the CLI boundary with code `non_utf8_argument`.

## Conversion and refusal semantics

`convert` either produces an expression whose occurrence set is
identical, or refuses (exit code 3) with a code naming the
unrepresentable construct. It never silently changes semantics.
Refusal codes include:

| Situation | Code pattern |
| --- | --- |
| POSIX both day fields restricted (OR) to Quartz/systemd | `posix_dom_dow_or_unrepresentable_in_<target>` |
| POSIX star-step day field plus restricted other day field (AND) to Quartz/systemd | `posix_star_step_and_dom_dow_unrepresentable_in_<target>` |
| systemd weekday and day-of-month both restricted (AND) to POSIX/Quartz | `systemd_and_dom_dow_unrepresentable_in_<target>` |
| Non-zero seconds to POSIX | `seconds_unrepresentable_in_posix` |
| Restricted year to POSIX | `year_unrepresentable_in_posix` |
| Quartz `L` / `L-n` / `LW` / `nW` / `xL` / `x#n` to POSIX or systemd | `<construct>_unrepresentable_in_<target>` |

One exactness subtlety is handled rather than refused: when one day
field covers every value, POSIX OR collapses to "every day" and
systemd AND collapses to the other field, so those conversions are
exact and are performed.

## DST policies

`next` and `equiv` take `--gap` and `--overlap` policies, and the
chosen policies are labelled in the output; each occurrence also
carries a `kind` label.

| Situation | Policy | Meaning | Occurrence kind |
| --- | --- | --- | --- |
| Wall time does not exist (spring forward) | `skip` | no occurrence that day | — |
| | `shift-forward` | move forward by the gap size | `gap_shift_forward` |
| | `shift-backward` | move backward by the gap size | `gap_shift_backward` |
| Wall time occurs twice (fall back) | `first` | earlier instant only | `overlap_first` |
| | `second` | later instant only | `overlap_second` |
| | `both` | both instants | `overlap_first`, `overlap_second` |
| Ordinary wall time | any | the single instant | `normal` |

Defaults: `next` uses gap `skip` and overlap `first`; `equiv` uses
gap `skip` and overlap `both`, so equivalence compares full
occurrence sets. A shifted occurrence that coincides with a regular
occurrence is deduplicated (this happens for the skipped day
2011-12-30 in Pacific/Apia under `shift-forward`). Half-hour DST
(Australia/Lord_Howe) and non-hour offsets (Asia/Kathmandu, +05:45)
are handled by the same mechanism. `next` searches up to 10 years
ahead and refuses with `no_occurrence_within_horizon` beyond that.
`equiv` compares occurrence sets over `--days` (default 366, at
most 3660) and reports the first divergence instant; horizons with
more than 250000 occurrences are refused as `horizon_too_dense`.

## AI-use disclosure

This project was built by a solo human entrant using AI tools.
AI assistance was used for planning, code generation, test
generation and audit assistance. The AI tools are disclosed tools,
not registered entrants or team members; the human entrant is
responsible for the submission.
