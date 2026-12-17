"""Overflow routing: keyframe stills may overflow to jix-omen when cruisah's queue is deep.

Policy (e07s01):
- keyframe still jobs go to jix-omen only when jix-omen is reachable and the cruisah queue depth
  exceeds ``worker_policy.overflow_queue_depth`` (2 by default);
- MiniMax H3 video, music and QA jobs always stay on their assigned backend;
- a sleeping jix-omen is never required: unreachable means stay on the primary worker.
"""

from __future__ import annotations

from typing import Any

from minimax_movies.comfy.workers import WorkersConfig

DEFAULT_OVERFLOW_QUEUE_DEPTH = 2
STILL_JOB_KINDS = frozenset({"keyframe_still", "still", "storyboard_still"})


def route(
    job_kind: str,
    primary_queue_depth: int,
    jix_omen_reachable: bool,
    *,
    overflow_queue_depth: int = DEFAULT_OVERFLOW_QUEUE_DEPTH,
    primary: str = "cruisah",
    overflow: str = "jix-omen",
) -> str:
    """Return the worker name for one job. Pure: no I/O, no config lookup."""
    kind = str(job_kind or "").strip().lower()
    if kind not in STILL_JOB_KINDS:
        return primary
    if not jix_omen_reachable:
        return primary
    try:
        depth = int(primary_queue_depth)
    except (TypeError, ValueError):
        return primary
    if depth > int(overflow_queue_depth):
        return overflow
    return primary


def route_for_config(
    config: WorkersConfig,
    job_kind: str,
    primary_queue_depth: int,
    jix_omen_reachable: bool,
) -> str:
    """Route one job using the worker names and threshold from config/workers.yaml."""
    policy = config.worker_policy or {}
    threshold = int(policy.get("overflow_queue_depth", DEFAULT_OVERFLOW_QUEUE_DEPTH))
    overflow_worker = config.overflow
    overflow_name = overflow_worker.name if overflow_worker is not None else "jix-omen"
    return route(
        job_kind,
        primary_queue_depth,
        jix_omen_reachable,
        overflow_queue_depth=threshold,
        primary=config.primary.name,
        overflow=overflow_name,
    )


def queue_depth(client: Any) -> int:
    """Number of running + pending prompts on a worker; unknown shapes count as 0."""
    data = client.queue()
    if not isinstance(data, dict):
        return 0
    running = data.get("queue_running") or []
    pending = data.get("queue_pending") or []
    return len(running) + len(pending)
