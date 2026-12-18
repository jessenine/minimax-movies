"""Minimal static HTML storyboard viewer generated from a movie workspace.

Single self-contained page (inline CSS, relative links to the workspace assets) showing the
final cut, each shot's storyboard still, prompt, state, QA summary, clip and contact sheet.
No external dependencies and no network access; everything is HTML-escaped.
"""

from __future__ import annotations

import html
import os
from pathlib import Path
from typing import Any

import yaml

from minimax_movies.errors import ViewerError
from minimax_movies.status.report import build_status


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _rel(target: Path, start_dir: Path) -> str:
    rel = os.path.relpath(str(target), str(start_dir))
    return rel.replace(os.sep, "/")


def _non_empty(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def build_viewer(movie_dir: str | Path, *, out_path: str | Path | None = None) -> Path:
    """Generate index.html for ``movie_dir`` and return its path."""
    movie = Path(movie_dir)
    plan_path = movie / "plan.yaml"
    if not plan_path.is_file():
        raise ViewerError(
            f"plan.yaml not found in {movie}; run `minimax_movies plan` first"
        )
    try:
        plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ViewerError(f"cannot read plan.yaml in {movie}: {exc}") from exc
    if not isinstance(plan, dict):
        raise ViewerError(f"plan.yaml in {movie} must be a mapping")
    try:
        report = build_status(movie)
    except (FileNotFoundError, ValueError) as exc:
        raise ViewerError(str(exc)) from exc
    out = Path(out_path) if out_path is not None else movie / "viewer" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    base_dir = out.parent

    plan_shots = {
        str(s.get("id")): s
        for s in (plan.get("shots") or [])
        if isinstance(s, dict) and s.get("id")
    }
    title = str(plan.get("title") or report.get("movie") or movie.name)
    counts = report.get("counts") or {}
    total_shots = len(report.get("shots") or [])
    total_duration = sum(float(s.get("duration_seconds") or 0) for s in plan_shots.values())

    parts: list[str] = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(title)} — storyboard</title>",
        "<style>",
        ":root{color-scheme:dark;--bg:#141414;--card:#1e1e1e;--line:#333;--ink:#eaeaea;--dim:#9a9a9a;--accent:#d9a441}",
        "*{box-sizing:border-box}",
        "body{margin:0;padding:28px;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,'Segoe UI',sans-serif;line-height:1.45}",
        "h1{margin:0 0 4px;font-size:1.7rem;letter-spacing:-.02em}",
        "h2{margin:0 0 10px;font-size:1.1rem}",
        ".meta{color:var(--dim);font-size:.9rem;margin-bottom:18px}",
        ".pill{display:inline-block;padding:2px 9px;border:1px solid var(--line);border-radius:999px;margin-right:6px;font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}",
        ".state-planned{color:#888}.state-stilled{color:#6fb3d9}.state-rendered{color:#e0b25c}.state-qa_passed{color:#8fd18f}.state-assembled{color:#67d07a}",
        ".final{border:1px solid var(--line);border-radius:10px;padding:16px;margin:18px 0;background:var(--card)}",
        "video{max-width:100%;width:720px;border-radius:8px;display:block;margin-top:8px;background:#000}",
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}",
        ".card{border:1px solid var(--line);border-radius:10px;padding:16px;background:var(--card);display:flex;flex-direction:column;gap:10px}",
        ".still{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:6px;background:#0b0b0b;border:1px solid var(--line)}",
        ".placeholder{width:100%;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center;border:1px dashed var(--line);border-radius:6px;color:var(--dim);font-size:.85rem;background:#0b0b0b}",
        ".prompt{font-size:.93rem;margin:0}",
        ".details{font-size:.82rem;color:var(--dim);margin:0}",
        ".qa{border-top:1px solid var(--line);padding-top:8px;font-size:.84rem}",
        ".links{display:flex;gap:10px;flex-wrap:wrap;font-size:.84rem}",
        "a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}",
        ".thumb{width:100%;border-radius:6px;border:1px solid var(--line)}",
        "</style>",
        "</head>",
        "<body>",
        f"<h1>{_esc(title)}</h1>",
        f'<div class="meta">{_esc(report.get("movie") or movie.name)} · {total_shots} shot(s) · '
        f"{total_duration:g}s planned · "
        + " ".join(
            f'<span class="pill">{_esc(k)} {int(v)}</span>'
            for k, v in sorted(counts.items())
            if int(v) > 0
        )
        + "</div>",
    ]

    final_section = report.get("final")
    if isinstance(final_section, dict):
        final_rel = str(final_section.get("file") or "")
        final_path = movie / final_rel
        parts.append('<section class="final">')
        parts.append("<h2>Final cut</h2>")
        if final_section.get("present") and _non_empty(final_path):
            parts.append(
                f'<video controls preload="metadata" src="{_esc(_rel(final_path, base_dir))}"></video>'
            )
            link = _rel(final_path, base_dir)
            parts.append(
                f'<p class="details">{_esc(final_rel)} · <a href="{_esc(link)}">open video</a>'
                + (
                    f" · expected {float(final_section.get('expected_duration_seconds') or 0):g}s"
                    if final_section.get("expected_duration_seconds") is not None
                    else ""
                )
                + "</p>"
            )
            if final_section.get("allow_partial"):
                parts.append('<p class="details">partial cut (allow_partial)</p>')
        else:
            parts.append(f'<p class="details">not present yet ({_esc(final_rel)})</p>')
        parts.append("</section>")

    parts.append('<section class="grid">')
    for entry in report.get("shots") or []:
        shot_id = str(entry.get("shot") or "?")
        shot_plan = plan_shots.get(shot_id, {})
        state = str(entry.get("state") or "planned")
        still_rel = entry.get("still")
        still_path = movie / str(still_rel) if still_rel else None
        parts.append('<article class="card">')
        parts.append(
            f'<div><h2>{_esc(shot_id)} '
            f'<span class="pill state-{_esc(state)}">{_esc(state)}</span></h2></div>'
        )
        if still_path is not None and _non_empty(still_path):
            parts.append(
                f'<img class="still" src="{_esc(_rel(still_path, base_dir))}" alt="{_esc(shot_id)} storyboard still">'
            )
        else:
            parts.append('<div class="placeholder">no storyboard still yet</div>')
        prompt = str(shot_plan.get("prompt") or "")
        action = str(shot_plan.get("action") or "")
        parts.append(f'<p class="prompt">{_esc(prompt)}</p>')
        if action:
            parts.append(f'<p class="details"><strong>Action:</strong> {_esc(action)}</p>')
        details: list[str] = []
        if entry.get("duration_seconds") is not None:
            details.append(f"{float(entry['duration_seconds']):g}s")
        if entry.get("seed") is not None:
            details.append(f"seed {entry['seed']}")
        if entry.get("worker"):
            details.append(f"worker {entry['worker']}")
        if shot_plan.get("width") and shot_plan.get("height"):
            details.append(f"{shot_plan['width']}x{shot_plan['height']}")
        if shot_plan.get("fps"):
            details.append(f"{shot_plan['fps']} fps")
        if details:
            parts.append(f'<p class="details">{_esc(" · ".join(details))}</p>')

        qa = entry.get("qa") if isinstance(entry.get("qa"), dict) else None
        if qa:
            qa_bits = []
            if qa.get("verdict"):
                qa_bits.append(str(qa["verdict"]))
            if qa.get("backend"):
                qa_bits.append(f"via {qa['backend']}")
            if qa.get("takes"):
                qa_bits.append(f"{qa['takes']} take(s)")
            parts.append('<div class="qa">')
            parts.append(f"<div><strong>QA:</strong> {_esc(' · '.join(qa_bits) or 'n/a')}</div>")
            if qa.get("reason"):
                parts.append(f"<div>{_esc(qa['reason'])}</div>")
            parts.append("</div>")
        notes = [str(n) for n in (entry.get("notes") or [])]
        if notes:
            parts.append(f'<p class="details">{_esc(" · ".join(notes))}</p>')

        links: list[str] = []
        clip_rel = entry.get("clip")
        clip_path = movie / str(clip_rel) if clip_rel else None
        if clip_path is not None and _non_empty(clip_path):
            links.append(
                f'<a href="{_esc(_rel(clip_path, base_dir))}">clip</a>'
            )
        contact = movie / "shots" / shot_id / "qa-contact-sheet.png"
        if _non_empty(contact):
            links.append(
                f'<a href="{_esc(_rel(contact, base_dir))}">QA contact sheet</a>'
            )
        if links:
            parts.append(f'<div class="links">{" ".join(links)}</div>')
        parts.append("</article>")
    parts.append("</section>")
    parts.append("</body>")
    parts.append("</html>")
    out.write_text("\n".join(p for p in parts if p is not None) + "\n", encoding="utf-8")
    return out
