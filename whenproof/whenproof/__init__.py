"""WhenProof: cron-dialect parser, converter and occurrence prover."""

from .core import (
    DIALECTS,
    GAP_POLICIES,
    OVERLAP_POLICIES,
    Refusal,
    Schedule,
    UsageError,
    WPError,
    convert,
    equivalence,
    explain,
    next_occurrences,
    occurrences_between,
    parse_expression,
)

__all__ = [
    "DIALECTS",
    "GAP_POLICIES",
    "OVERLAP_POLICIES",
    "Refusal",
    "Schedule",
    "UsageError",
    "WPError",
    "convert",
    "equivalence",
    "explain",
    "next_occurrences",
    "occurrences_between",
    "parse_expression",
]

__version__ = "1.0.0"
