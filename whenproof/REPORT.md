# WhenProof — build report

Artifact: `code-olympics-precision-roman-20261218.tar.gz`, staged at
`/srv/fleet-staging/code-olympics-precision-roman-20261218/` on the
build node (mode 644). The tarball's byte count and SHA-256 are
reported in the job evidence outside the tarball, since a file cannot
contain the hash of an archive that contains itself. Inside the
tarball, `SHA256SUMS` covers every file except itself, and
`MANIFEST.json` lists every file except `MANIFEST.json` and
`SHA256SUMS` with byte counts and SHA-256 hashes. `GITLOG.txt`
records the commit history; the `.git` directory itself is excluded
so that `SHA256SUMS` stays stable and verifiable. All commit
timestamps fall inside the event window
(2026-12-18T18:00Z to 2026-12-21T18:00Z); see `GITLOG.txt`.

Test suite: one command from a clean extraction,
`python3 -m unittest discover`, 222 tests, all passing at packaging
time. Counts in the job evidence match the observed suite output.

## Claim map: README capability claims to named tests

Every capability claim in `README.md` is covered by the named tests
below. There are no untested capability claims in the README.

| README claim | Tests |
| --- | --- |
| POSIX 5-field parsing: lists, ranges, steps, names, 0/7 Sunday | `tests.test_parse.PosixParseTests.test_posix_valid_00` … `_17` |
| Quartz 6/7-field parsing: `?`, `L`, `LW`, `L-n`, `nW`, `xL`, `x#n`, names, year | `tests.test_parse.QuartzParseTests.test_quartz_valid_00` … `_19` |
| systemd subset: aliases, weekday lists/ranges, date, time, `..` ranges, steps | `tests.test_parse.SystemdParseTests.test_systemd_valid_00` … `_19` |
| systemd `~` and timezone suffix refused with codes | `ErrorPositionTests.test_systemd_tilde_is_coded_refusal`, `test_systemd_timezone_suffix_is_coded_refusal` |
| Malformed input: coded errors, field index, character position | `InvalidParseTests.test_invalid_00` … `_36`, `ErrorPositionTests.test_field_index_and_position_reported`, `test_position_in_later_field` |
| Length/field/list caps, huge numbers, control characters | `ErrorPositionTests.test_length_cap`, `FuzzTests.test_seeded_long_input_fuzz_capped`, `test_huge_number_rejected_without_overflow`, `test_many_list_items_capped`, `test_control_characters_rejected_with_position` |
| Seeded malformed fuzz: no traceback, no hang | `FuzzTests.test_seeded_malformed_fuzz_no_traceback_no_hang`, `CliTests.test_cli_malformed_fuzz_subprocess_no_traceback` |
| Non-UTF-8 argv rejected at CLI boundary | `CliTests.test_cli_non_utf8_argv` |
| CLI subcommands parse/next/convert/equiv/explain, JSON and human output | `CliTests.test_cli_parse_human`, `test_cli_parse_json`, `test_cli_next_json_labels_policies`, `test_cli_convert_human`, `test_cli_explain`, `test_cli_equiv` |
| Exit codes 0/2/3/4, no tracebacks | `CliTests.test_cli_parse_error_exit_2`, `test_cli_refusal_exit_3`, `test_cli_usage_exit_4_unknown_command`, `test_cli_usage_exit_4_missing_option`, `test_cli_usage_exit_4_unknown_option`, `test_cli_help_exit_0`, `test_cli_json_error_shape` |
| POSIX Vixie OR semantics; star-step AND semantics | `OffsetAndCalendarTests.test_posix_dom_dow_or_semantics`, `test_posix_star_step_is_and_semantics`, `OraclePropertyTests.test_oracle_posix_or_semantics_new_york`, `test_oracle_posix_star_step_berlin` |
| systemd AND semantics | `OffsetAndCalendarTests.test_systemd_and_semantics`, `OraclePropertyTests.test_oracle_systemd_and_berlin` |
| DST gap policies skip/shift-forward/shift-backward, policy-labelled | `DstGapTests.test_new_york_spring_forward_skip`, `test_new_york_spring_forward_shift_forward`, `test_new_york_spring_forward_shift_backward`, `test_berlin_spring_forward_skip`, `test_berlin_spring_forward_shift_forward` |
| DST overlap policies first/second/both, policy-labelled | `DstOverlapTests.test_new_york_fall_back_first`, `test_new_york_fall_back_second`, `test_new_york_fall_back_both`, `test_berlin_fall_back_both` |
| Australia/Lord_Howe half-hour DST (gap and overlap) | `DstGapTests.test_lord_howe_half_hour_gap_skip`, `test_lord_howe_half_hour_gap_shift_forward`, `test_lord_howe_half_hour_gap_shift_backward`, `DstOverlapTests.test_lord_howe_half_hour_overlap_both` |
| Pacific/Apia skipped day 2011-12-30 | `DstGapTests.test_apia_skipped_day_skip`, `test_apia_skipped_day_shift_forward_merges` |
| Asia/Kathmandu +05:45 offset | `OffsetAndCalendarTests.test_kathmandu_quarter_hour_offset` |
| Leap years including 2100 not a leap year | `OffsetAndCalendarTests.test_leap_day`, `test_year_2100_is_not_a_leap_year`, `MonthEndConstructTests.test_last_day_leap_february` |
| `L`/`L-n`/`LW`/`nW`/`xL`/`x#n` month-end edges | `MonthEndConstructTests.test_last_day_of_month`, `test_last_day_offset`, `test_last_weekday`, `test_nearest_weekday_saturday`, `test_nearest_weekday_sunday`, `test_nearest_weekday_first_of_month_saturday`, `test_nearest_weekday_last_day_sunday`, `test_last_friday_of_month`, `test_third_friday_of_month`, `test_fifth_monday_skips_short_months` |
| Brute-force oracle property tests, POSIX and Quartz, ≥3 timezones with DST each | `OraclePropertyTests.test_oracle_posix_new_york_spring`, `test_oracle_posix_berlin_fall`, `test_oracle_posix_lord_howe_spring`, `test_oracle_quartz_new_york_fall_seconds`, `test_oracle_quartz_berlin_spring`, `test_oracle_quartz_lord_howe_fall`, `test_oracle_quartz_nth_weekday_berlin`, `test_oracle_quartz_last_weekday_new_york`, `test_oracle_quartz_nearest_weekday_lord_howe` |
| Exact conversion round-trips occurrence sets over a DST horizon | `ExactConversionTests.test_exact_00` … `_25` |
| Coded conversion refusals naming the construct, incl. full-coverage exact collapses | `RefusalTests.test_refusal_00` … `_16`, `ExactConversionTests.test_exact_18` … `_22` |
| Equivalence over bounded horizon, first divergence | `EquivalenceTests.test_equivalent_across_dialects`, `test_first_divergence_reported`, `test_divergence_in_b`, `test_posix_or_not_equivalent_to_systemd_and`, `test_equiv_labels_policies` |
| Horizon caps: `horizon_too_dense`, `no_occurrence_within_horizon` | `EquivalenceTests.test_horizon_too_dense_refusal`, `OffsetAndCalendarTests.test_feb_30_never_occurs_refusal`, `test_dense_schedule_next_not_capped_by_equiv_limit` |
| README examples reproduce byte-for-byte; AI disclosure present | `ReadmeExampleTests.test_readme_examples_reproduce_byte_for_byte`, `test_readme_has_examples`, `test_readme_ai_disclosure_present` |

## Caveats

- Build/test node host key: the build node's ED25519 host key
  (fingerprint
  `SHA256:iWkTbz6cjZA2bNjYQmGvnuqt0ZhNS8VZuyiiPO82YYY`) was accepted
  on first use into a job-local known-hosts file during planning;
  no recorded pin for that fingerprint was available in local
  operating notes, so the key is consistent across this job's
  connections but not verified against an independent record. The
  second staging node's host key matched its recorded fingerprint
  `SHA256:aXlkiFvfChP+ZqxW6BelBOIQ6sLoDBLTXmJHUBWSIpY` before
  connecting.
- The systemd dialect is the documented subset in `README.md`, not
  all of systemd `OnCalendar`; constructs outside the subset are
  refused with codes rather than approximated.
- Quartz expressions restricting both day fields are rejected, as
  Quartz itself does not support that combination; use `?`.
- Equivalence is proved over the stated bounded horizon only, by
  occurrence-set comparison; it is not a symbolic proof for all
  time.
- No secrets, keys or private data are included in the tarball.
