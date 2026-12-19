"""Typed errors shared across studio stages (see specs/tech-architecture/COMPONENTS_LATEST.md)."""

from __future__ import annotations


class BenchError(Exception):
    """A benchmark suite is missing, malformed, or could not be evaluated."""


class ViewerError(Exception):
    """The static storyboard viewer could not be generated from a workspace."""



class FinishingError(Exception):
    """A finishing preset or post-production configuration is invalid."""


class SourceError(Exception):
    """A user-supplied source could not be resolved (missing file, bad link, unsupported type)."""

    def __init__(self, origin: str | None, reason: str) -> None:
        self.origin = origin
        self.reason = reason
        text = f"{reason}: {origin}" if origin else reason
        super().__init__(text)


class QaUnavailable(Exception):
    """Every vision backend failed or returned an unusable reply."""

    def __init__(
        self,
        backends: list[str],
        message: str | None = None,
        errors: list[dict] | None = None,
    ) -> None:
        self.backends = list(backends)
        self.errors = list(errors or [])
        super().__init__(
            message or f"all vision backends failed: {', '.join(self.backends) or 'none'}"
        )


class QaError(Exception):
    """Shot QA could not sample frames or apply the retry policy; ``shot`` names the shot."""

    def __init__(self, message: str, shot: str | None = None) -> None:
        self.shot = shot
        super().__init__(message)


class WorkerError(Exception):
    """A ComfyUI worker failed: HTTP status, rejected graph, transport failure or timeout."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        node: str | None = None,
        field: str | None = None,
        prompt_id: str | None = None,
    ) -> None:
        self.status = status
        self.node = node
        self.field = field
        self.prompt_id = prompt_id
        super().__init__(message)


class CapabilityError(Exception):
    """A worker lacks a required node or model choice; the snapshot is never recorded as a pass."""

    def __init__(self, message: str, *, node: str | None = None, field: str | None = None) -> None:
        self.node = node
        self.field = field
        super().__init__(message)


class CharacterLockError(Exception):
    """A character reference package is incomplete or invalid for locked generation."""

    def __init__(self, message: str, *, gaps: list[str] | None = None, file: str | None = None) -> None:
        self.gaps = list(gaps or [])
        self.file = file
        super().__init__(message)


class ContractError(Exception):
    """A shot scene contract is missing required fields or uses unknown fields."""

    def __init__(self, message: str, shot: str | None = None) -> None:
        self.shot = shot
        super().__init__(message)


class StoryboardError(Exception):
    """A still could not be built or downloaded; ``shot`` names the failing shot when known."""

    def __init__(self, message: str, shot: str | None = None) -> None:
        self.shot = shot
        super().__init__(message)


class ShootError(Exception):
    """A shot could not be built, rendered or downloaded; ``shot`` names the shot."""

    def __init__(self, message: str, shot: str | None = None) -> None:
        self.shot = shot
        super().__init__(message)


class ClipProbeError(Exception):
    """ffprobe disagreed with the plan; carries shot, expected and actual values."""

    def __init__(self, message: str, *, shot: str | None = None, expected=None, actual=None) -> None:
        self.shot = shot
        self.expected = expected
        self.actual = actual
        super().__init__(message)


class AssembleError(Exception):
    """Final-cut assembly failed: unfinished shots, missing audio or ffprobe gate mismatch."""

    def __init__(
        self,
        message: str,
        *,
        shot: str | None = None,
        expected=None,
        actual=None,
        file: str | None = None,
    ) -> None:
        self.shot = shot
        self.expected = expected
        self.actual = actual
        self.file = file
        super().__init__(message)


class AudioError(Exception):
    """Music or dialogue audio generation failed; ``file`` names the audio file when known."""

    def __init__(self, message: str, *, shot: str | None = None, file: str | None = None) -> None:
        self.shot = shot
        self.file = file
        super().__init__(message)
