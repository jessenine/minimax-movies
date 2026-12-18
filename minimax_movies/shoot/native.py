"""Native mac-studio h3-metal shoot backend (e13s01).

Builds argv lists for ssh/scp around the FastH3 Metal runner built at
``zuiho-kai/h3-metal``. Every local process invocation uses an argv list (never
shell=True); the remote command shell-quotes each argument separately.
"""

from __future__ import annotations

import posixpath
import shlex
import subprocess
import uuid
from pathlib import Path
from typing import Any, Callable

from minimax_movies.comfy.workers import Worker
from minimax_movies.errors import WorkerError

CommandRunner = Callable[[list[str], float], Any]


def _default_runner(argv: list[str], timeout: float) -> Any:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value or "")


class H3MetalClient:
    """Execute a FastH3 shot on mac-studio over ssh and return the local clip."""

    def __init__(
        self,
        worker: Worker,
        render_defaults: dict[str, Any] | None = None,
        *,
        command_runner: CommandRunner | None = None,
        job_id_factory: Callable[[str, int], str] | None = None,
    ) -> None:
        if worker.kind != "h3-metal":
            raise WorkerError(
                f"worker {worker.name}: H3MetalClient requires kind h3-metal, got {worker.kind}"
            )
        self.worker = worker
        raw = worker.raw
        self.ssh_target = str(raw["ssh_target"])
        self.ssh_options = [str(option) for option in (raw.get("ssh_options") or [])]
        self.binary = str(raw["binary"])
        self.model_dir = str(raw["model_dir"])
        self.remote_dir = str(raw["remote_dir"]).rstrip("/")
        self.env_path = str(raw.get("env_path") or "")
        render = raw.get("render") if isinstance(raw.get("render"), dict) else {}
        self.fasth3 = bool(render.get("fasth3", True))
        self.steps = int(render.get("steps", 4))
        self.use_int8_row_fc2 = bool(render.get("use_int8_row_fc2", True))
        self.vae_bf16 = bool(render.get("vae_bf16", True))
        self.render_defaults = dict(render_defaults or {})
        self._runner = command_runner or _default_runner
        self._job_id_factory = job_id_factory or (
            lambda shot_id, seed: f"{shot_id}-{seed}-{uuid.uuid4().hex[:8]}"
        )

    # --- command/transport helpers ----------------------------------------

    def _ssh_prefix(self, *, scp: bool = False) -> list[str]:
        argv = ["scp" if scp else "ssh"]
        for option in self.ssh_options:
            argv.extend(["-o", option])
        return argv

    def _run(self, argv: list[str], timeout: float) -> Any:
        try:
            result = self._runner(argv, float(timeout))
        except subprocess.TimeoutExpired as exc:
            raise WorkerError(
                f"native {argv[0]} timed out after {timeout}s: {exc}"
            ) from exc
        except OSError as exc:
            raise WorkerError(f"native {argv[0]} failed to start: {exc}") from exc
        returncode = int(getattr(result, "returncode", 1))
        if returncode != 0:
            detail = (
                _text(getattr(result, "stderr", ""))
                or _text(getattr(result, "stdout", ""))
                or "no output"
            ).strip()
            raise WorkerError(f"native {argv[0]} command failed (rc={returncode}): {detail}")
        return result

    def _ssh(self, command: str, timeout: float = 60.0) -> Any:
        argv = self._ssh_prefix() + [self.ssh_target, command]
        return self._run(argv, timeout)

    def _scp(self, source: str, destination: str, timeout: float = 300.0) -> Any:
        argv = self._ssh_prefix(scp=True) + [source, destination]
        return self._run(argv, timeout)

    # --- validation --------------------------------------------------------

    @staticmethod
    def _validate_geometry(shot_id: str, width: int, height: int) -> None:
        limit = 768 * 1344
        if (
            width < 32
            or height < 32
            or width % 32 != 0
            or height % 32 != 0
            or width * height > limit
        ):
            raise WorkerError(
                f"shot {shot_id}: h3-metal geometry {width}x{height} is invalid: width and "
                f"height must be multiples of 32 and at least 32, and width*height must be "
                f"<= {limit} (768*1344)"
            )

    # --- render ------------------------------------------------------------

    def render(
        self,
        shot: dict[str, Any],
        *,
        prompt: str,
        first_frame: Path | None = None,
        references: list[Path] | None = None,
        seed: int,
        width: int,
        height: int,
        frames: int,
        output_path: Path,
        timeout: float | None = None,
    ) -> str:
        shot_id = str(shot.get("id") or "shot")
        if references:
            raise WorkerError(
                f"shot {shot_id}: native h3-metal backend has no Ref2VA weights; "
                "reference-image conditioning is not supported"
            )
        self._validate_geometry(shot_id, int(width), int(height))
        if int(frames) <= 0:
            raise WorkerError(f"shot {shot_id}: frames must be positive, got {frames}")
        if not str(prompt or "").strip():
            raise WorkerError(f"shot {shot_id}: native h3-metal needs a non-empty prompt")
        if first_frame is not None:
            first = Path(first_frame)
            if not first.is_file() or first.stat().st_size <= 0:
                raise WorkerError(
                    f"shot {shot_id}: first-frame image missing or empty: {first}"
                )
        else:
            first = None

        job_id = self._job_id_factory(shot_id, int(seed))
        remote_job = posixpath.join(self.remote_dir, job_id)
        remote_first = posixpath.join(remote_job, "first.png") if first is not None else None
        remote_out = posixpath.join(remote_job, "out.mp4")
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = output_path.with_name(output_path.name + ".native.part")
        render_timeout = float(
            timeout
            if timeout is not None
            else self.render_defaults.get("job_timeout_seconds", 5400)
        )

        binary_dir = posixpath.dirname(self.binary) or "."
        render_parts: list[str] = []
        if self.env_path:
            render_parts.append(f"PATH={shlex.quote(self.env_path)}:$PATH")
        if self.vae_bf16:
            render_parts.append("H3_VAE_BF16=1")
        args = [shlex.quote(self.binary), "-d", shlex.quote(self.model_dir)]
        if self.fasth3:
            args.append("--fasth3")
        if self.use_int8_row_fc2:
            args.append("--use-int8-row-fc2")
        args.extend(
            [
                "-p",
                shlex.quote(str(prompt)),
                "--width",
                str(int(width)),
                "--height",
                str(int(height)),
                "--frames",
                str(int(frames)),
                "--steps",
                str(int(self.steps)),
                "--seed",
                str(int(seed)),
            ]
        )
        if remote_first is not None:
            args.extend(["--first-frame", shlex.quote(remote_first)])
        args.extend(["-o", shlex.quote(remote_out)])
        env_prefix = " ".join(render_parts)
        render_cmd = f"cd {shlex.quote(binary_dir)} && "
        if env_prefix:
            render_cmd += env_prefix + " "
        render_cmd += " ".join(args)

        created = False
        primary_error: BaseException | None = None
        cleanup_error: BaseException | None = None
        try:
            self._ssh(f"mkdir -p {shlex.quote(remote_job)}", timeout=60)
            created = True
            if remote_first is not None:
                self._scp(str(first), f"{self.ssh_target}:{remote_first}", timeout=300)
            self._ssh(render_cmd, timeout=render_timeout)
            if tmp_path.exists():
                tmp_path.unlink()
            self._scp(f"{self.ssh_target}:{remote_out}", str(tmp_path), timeout=300)
            if not tmp_path.is_file() or tmp_path.stat().st_size <= 0:
                raise WorkerError(
                    f"shot {shot_id}: native h3-metal returned no clip for job {job_id}"
                )
        except BaseException as exc:
            primary_error = exc
        finally:
            if created:
                try:
                    self._ssh(f"rm -rf {shlex.quote(remote_job)}", timeout=60)
                except BaseException as exc:
                    cleanup_error = exc
            if primary_error is not None or cleanup_error is not None:
                if tmp_path.exists():
                    tmp_path.unlink()
            if primary_error is not None:
                raise primary_error
            if cleanup_error is not None:
                raise cleanup_error
        try:
            tmp_path.replace(output_path)
        except OSError as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            raise WorkerError(f"shot {shot_id}: failed to store native clip: {exc}") from exc
        return job_id
