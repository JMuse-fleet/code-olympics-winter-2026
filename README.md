# WhenProof — Code Olympics Winter Championship 2026

**Discipline: Precision.** Solo entry by Mu Yu (Jin), AI-assisted.

WhenProof is a cron-dialect parser, converter and occurrence prover. It parses POSIX cron, Quartz cron and a documented subset of systemd `OnCalendar` expressions, computes next occurrences in a named IANA timezone under explicit DST policies, converts between dialects exactly or refuses with a coded reason, and proves or refutes equivalence of two expressions over a bounded horizon by comparing occurrence sets.

The complete project, exactly as audited, is in [`whenproof/`](whenproof/). Its README contains the full dialect coverage, refusal semantics, DST policies and worked examples.

## How to run

Python 3.9 or newer, standard library only, no installation step:

```sh
git clone https://github.com/JMuse-fleet/code-olympics-winter-2026.git
cd code-olympics-winter-2026/whenproof
python3 -m whenproof --help
python3 -m unittest discover
```

The last command runs the full test suite (222 tests) from the project root with one command.

## See it run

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

More worked examples, reproduced byte-for-byte by the test suite, are in [`whenproof/README.md`](whenproof/README.md).

## Decisions

- Exactness over approximation: `convert` either produces an expression with an identical occurrence set or refuses with a code naming the unrepresentable construct. It never silently changes semantics.
- DST behaviour is explicit: gap and overlap policies are chosen by the caller, labelled in the output, and each occurrence carries a kind label.
- Hostile input posture: length, field and list caps, coded errors with field index and character position, no `eval`, non-UTF-8 arguments rejected at the CLI boundary, and the CLI never prints a traceback.
- Equivalence is proved over a stated bounded horizon by occurrence-set comparison, with the first divergence instant reported; it is not claimed as a symbolic proof for all time.
- The systemd dialect is a documented subset; constructs outside it are refused with codes rather than approximated.

## AI disclosure

This project was built by a solo human entrant using AI tools. AI assistance was used for planning, code generation, test generation and audit assistance. The AI tools are disclosed tools, not registered entrants or team members; the human entrant is responsible for the submission and can explain the code.

All project code was written within the official competition window, 2026-12-18 18:00 UTC to 2026-12-21 18:00 UTC. The audited artifact tarball SHA-256 is `f16c68bdc295df5138dabab520b835bdfcee06b7f3bbb5a5ed4af68e7a716bf7`; the files under `whenproof/` are its exact contents, verifiable against `whenproof/SHA256SUMS`.
