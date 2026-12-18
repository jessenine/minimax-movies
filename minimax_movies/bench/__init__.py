"""Mini benchmark suite: graded rubric judge + deterministic artifact evaluation."""

from minimax_movies.bench.rubric import RUBRIC_VERSION, judge_rubric, parse_rubric
from minimax_movies.bench.runner import BenchError, evaluate_suite, format_summary, load_suite, write_report

__all__ = [
    "RUBRIC_VERSION",
    "judge_rubric",
    "parse_rubric",
    "BenchError",
    "evaluate_suite",
    "format_summary",
    "load_suite",
    "write_report",
]
