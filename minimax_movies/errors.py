"""Typed errors shared across studio stages (see specs/tech-architecture/COMPONENTS_LATEST.md)."""

from __future__ import annotations


class SourceError(Exception):
    """A user-supplied source could not be resolved (missing file, bad link, unsupported type)."""

    def __init__(self, origin: str | None, reason: str) -> None:
        self.origin = origin
        self.reason = reason
        text = f"{reason}: {origin}" if origin else reason
        super().__init__(text)


class QaUnavailable(Exception):
    """Every vision backend failed or returned an unusable reply."""

    def __init__(self, backends: list[str], message: str | None = None) -> None:
        self.backends = list(backends)
        super().__init__(
            message or f"all vision backends failed: {', '.join(self.backends) or 'none'}"
        )
