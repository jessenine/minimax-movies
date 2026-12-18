"""Shot QA retry policy: quality-mode take budget, seed derivation and QA records."""

from __future__ import annotations

from typing import Any, Callable

from minimax_movies.errors import QaError

QUALITY_TAKES = {"draft": 1, "polished": 3}
QA_STATUSES = {"pass": "passed", "fail": "qa_failed", "qa_unavailable": "qa_unavailable"}


def max_takes(quality_mode: str) -> int:
    mode = str(quality_mode or "").strip().lower()
    try:
        return QUALITY_TAKES[mode]
    except KeyError:
        raise QaError(
            f"unknown deliverable.quality_mode {quality_mode!r}; expected one of "
            f"{', '.join(sorted(QUALITY_TAKES))}"
        ) from None


def seed_for_take(base_seed: int, take_number: int) -> int:
    """Take 1 uses the plan seed; each retry advances by 1000 (base + (take - 1) x 1000)."""
    return int(base_seed) + max(0, int(take_number) - 1) * 1000


def run_with_retries(
    *,
    quality_mode: str,
    base_seed: int,
    run_take: Callable[[int, int], dict[str, Any]],
    on_attempt: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run takes until a pass, a terminal qa_unavailable, or the quality-mode budget is spent."""
    budget = max_takes(quality_mode)
    attempts: list[dict[str, Any]] = []
    final_status = "qa_failed"
    for take_number in range(1, budget + 1):
        seed = seed_for_take(base_seed, take_number)
        result = run_take(take_number, seed)
        verdict = str(result.get("verdict") or "")
        if verdict not in QA_STATUSES:
            raise QaError(f"unexpected QA verdict {verdict!r} for take {take_number}")
        attempt = {
            "take": take_number,
            "seed": seed,
            "prompt_id": result.get("prompt_id"),
            "verdict": verdict,
            "reason": str(result.get("reason") or ""),
            "backend": result.get("backend"),
            "errors": list(result.get("errors") or []),
            "attempted_backends": list(result.get("attempted_backends") or []),
            "contact_sheet": result.get("contact_sheet"),
            "frames": list(result.get("frames") or []),
            "clip_digest": result.get("clip_digest"),
            "worker_attempts": int(result.get("worker_attempts") or 1),
        }
        if "checks" in result:
            attempt["checks"] = result.get("checks")
        attempts.append(attempt)
        if on_attempt is not None:
            on_attempt(attempt)
        if verdict == "pass":
            final_status = "passed"
            break
        if verdict == "qa_unavailable":
            final_status = "qa_unavailable"
            break
        final_status = "qa_failed"
    return {
        "status": final_status,
        "quality_mode": str(quality_mode).strip().lower(),
        "max_takes": budget,
        "base_seed": int(base_seed),
        "takes": attempts,
    }


def record_retry_result(meta: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Write retry results into shot.json metadata; never marks qa_unavailable as passed."""
    qa = meta.setdefault("qa", {})
    if not isinstance(qa, dict):
        qa = {}
        meta["qa"] = qa
    qa["quality_mode"] = result.get("quality_mode")
    qa["max_takes"] = result.get("max_takes")
    qa["attempts"] = list(result.get("takes") or [])
    qa["status"] = result.get("status")
    takes = qa["attempts"]
    last = takes[-1] if takes else {}
    qa["frames"] = list(last.get("frames") or [])
    qa["contact_sheet"] = last.get("contact_sheet")
    if result.get("status") == "qa_unavailable":
        qa["attempted_backends"] = list(last.get("attempted_backends") or [])
        meta["status"] = "qa_unavailable"
    elif result.get("status") == "passed":
        qa["attempted_backends"] = list(last.get("attempted_backends") or [])
        meta["status"] = "done"
    else:
        qa["attempted_backends"] = list(last.get("attempted_backends") or [])
        meta["status"] = "qa_failed"
    return meta
