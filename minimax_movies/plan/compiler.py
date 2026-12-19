"""Compile a confirmed brief into a deterministic shot plan and storyboard script.

Pure logic, no network and no LLM: beats are split into shot actions in beat order, the runtime
budget is distributed deterministically, and prompts are assembled from brief fields so the same
brief always compiles to the same plan.

See specs/epics/e02-shot-plan/e02s01-plan-compiler.md for the contract.
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

import yaml

from minimax_movies.brief import brief_digest, check_brief
from minimax_movies.format_policy import delivery_resolution
from minimax_movies.interview.question_bank import QuestionBank

SCHEMA_VERSION = 1
MUSIC_CUE = "main-theme"
BEAT_ORDER = ("beginning", "middle", "ending")
# MiniMax H3 node inputs (width/height) step by 32 px; a plan resolution off that grid makes the
# worker job fail deep in the sampler, so the compiler snaps it down here and records the request.
ENGINE_SPATIAL_STEP = {
    "minimax-h3-image-to-video": 32,
    "minimax-h3-reference-to-video": 32,
}


class PlanError(Exception):
    """The brief cannot be compiled into a plan; ``shot`` names the shot when applicable."""

    def __init__(self, message: str, shot: str | None = None) -> None:
        self.shot = shot
        super().__init__(message)


def _split_sentences(text: str) -> list[str]:
    text = " ".join(str(text or "").split())
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_action(action: str) -> tuple[str, str] | None:
    """Split one action into two non-empty halves at a natural separator, deterministically."""
    for sep in (", and ", ", so ", ", ", "; ", " and "):
        pos = action.find(sep)
        if pos > 0 and pos + len(sep) < len(action) - 1:
            left = action[:pos].strip(" ,;.")
            right = action[pos + len(sep) :].strip(" ,;.")
            if len(left) >= 3 and len(right) >= 3:
                return left, right
    words = action.split()
    if len(words) >= 6:
        mid = len(words) // 2
        left = " ".join(words[:mid]).strip()
        right = " ".join(words[mid:]).strip()
        if left and right:
            return left, right
    return None


def _resolve_shots_needed(brief: dict) -> tuple[int, int, int, int | None]:
    fmt = brief.get("format") or {}
    render = brief.get("render") or {}
    deliverable = brief.get("deliverable") or {}
    runtime = int(fmt.get("target_runtime_seconds") or 0)
    if runtime <= 0:
        raise PlanError("format.target_runtime_seconds must be a positive integer")
    max_shot = int(render.get("max_shot_seconds") or 8)
    max_shots_raw = deliverable.get("max_shots")
    max_shots: int | None = None
    if max_shots_raw is not None:
        try:
            max_shots = int(max_shots_raw)
        except (TypeError, ValueError):
            max_shots = None
    shots_needed = math.ceil(runtime / max_shot)
    if max_shots is not None and max_shots > 0:
        shots_needed = min(shots_needed, max_shots)
    shots_needed = max(1, min(shots_needed, runtime))
    if shots_needed * max_shot < runtime:
        detail = f" (deliverable.max_shots={max_shots})" if max_shots is not None else ""
        raise PlanError(
            f"cannot fit {runtime}s of runtime into {shots_needed} shot(s) of at most "
            f"{max_shot}s{detail}; raise deliverable.max_shots or render.max_shot_seconds"
        )
    return runtime, max_shot, shots_needed, max_shots


def _distribute_durations(runtime: int, shots_needed: int) -> list[int]:
    base, remainder = divmod(runtime, shots_needed)
    return [base + (1 if index < remainder else 0) for index in range(shots_needed)]


def _build_actions(brief: dict, shots_needed: int) -> list[list[tuple[str, int]]]:
    """Return shots_needed groups of (action_text, beat_index)."""
    beats = (brief.get("story") or {}).get("beats") or {}
    actions: list[tuple[str, int]] = []
    for beat_index, beat_name in enumerate(BEAT_ORDER):
        for sentence in _split_sentences(beats.get(beat_name, "")):
            actions.append((sentence, beat_index))
    if not actions:
        raise PlanError("brief has no story beats to compile (story.beats.* is empty)")

    while len(actions) < shots_needed:
        # split the longest action that can still be split
        order = sorted(range(len(actions)), key=lambda i: (-len(actions[i][0]), i))
        split_done = False
        for idx in order:
            parts = _split_action(actions[idx][0])
            if parts is not None:
                beat_index = actions[idx][1]
                actions[idx : idx + 1] = [(parts[0], beat_index), (parts[1], beat_index)]
                split_done = True
                break
        if not split_done:
            break

    if len(actions) < shots_needed:
        raise PlanError(
            f"cannot create {shots_needed} distinct shot actions from the story beats; "
            "add more beat detail or lower the runtime"
        )

    if len(actions) > shots_needed:
        groups: list[list[tuple[str, int]]] = [[] for _ in range(shots_needed)]
        for i, item in enumerate(actions):
            group_index = min(shots_needed - 1, (i * shots_needed) // len(actions))
            groups[group_index].append(item)
        return groups

    return [[item] for item in actions]


def _word_tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", str(text or "").lower()) if len(w) >= 4]


def _score(text: str, target: str) -> int:
    target_tokens = set(_word_tokens(target))
    if not target_tokens:
        return 0
    return sum(1 for w in _word_tokens(text) if w in target_tokens)


def _parse_resolution(resolution: str) -> tuple[int, int]:
    match = re.match(r"^\s*(\d+)\s*x\s*(\d+)\s*$", str(resolution or ""))
    if not match:
        raise PlanError(f"format.resolution must look like WIDTHxHEIGHT (got {resolution!r})")
    return int(match.group(1)), int(match.group(2))


def _compile_shot(
    brief: dict,
    shot_id: str,
    order: int,
    scene: int,
    duration: int,
    action: str,
    beat_text: str,
    look: dict,
    characters: list[dict],
    width: int,
    height: int,
    fps: int,
    engine: str,
    seed: int,
) -> dict:
    style = str(look.get("style") or "").strip()
    setting = str(look.get("setting") or "").strip()
    lighting = str(look.get("lighting") or "").strip()
    palette = str(look.get("palette") or "").strip()
    camera = str(look.get("camera_language") or "").strip()
    if not style or not setting or not action.strip():
        raise PlanError(
            f"shot {shot_id}: empty prompt (look.style, look.setting and the action are required)",
            shot_id,
        )

    known = {str(c.get("name")) for c in characters if isinstance(c, dict)}
    known_lower = {name.lower(): name for name in known if name}

    # character references: names mentioned in the scene's beats, plus explicit @name tokens
    references: list[str] = []
    for character in characters:
        if not isinstance(character, dict):
            continue
        name = str(character.get("name") or "")
        if not name:
            continue
        pattern = r"\b" + re.escape(name) + r"\b"
        if re.search(pattern, beat_text, flags=re.IGNORECASE):
            if name not in references:
                references.append(name)
    for token in re.findall(r"@([A-Za-z][A-Za-z0-9_-]*)", action):
        canonical = known_lower.get(token.lower())
        if canonical is None:
            raise PlanError(f"shot {shot_id}: unknown character '{token}' referenced", shot_id)
        if canonical not in references:
            references.append(canonical)

    anchors_by_character = {
        str(c.get("name")): [str(a) for a in (c.get("appearance_anchors") or [])]
        for c in characters
        if isinstance(c, dict) and c.get("name")
    }
    anchor_clauses = []
    for name in references:
        anchors = anchors_by_character.get(name) or []
        if anchors:
            anchor_clauses.append(f"{name}: {', '.join(anchors)}")

    parts = [style, f"Setting: {setting}"]
    if lighting:
        parts.append(f"Lighting: {lighting}")
    if palette:
        parts.append(f"Palette: {palette}")
    parts.append(f"Action: {action}")
    if anchor_clauses:
        parts.append("Character anchors: " + "; ".join(anchor_clauses))
    prompt = ". ".join(p.rstrip(".") for p in parts) + "."

    motion = (
        f"{camera or 'locked-off frame'}; natural motion following the action: {action}"
    )

    return {
        "id": shot_id,
        "order": order,
        "scene": scene,
        "duration_seconds": duration,
        "action": action,
        "prompt": prompt,
        "motion": motion,
        "camera": camera,
        "references": references,
        "audio": {"dialogue": [], "sfx": []},
        "music_cue": MUSIC_CUE,
        "engine": engine,
        "width": width,
        "height": height,
        "fps": fps,
        "seed": seed,
    }


def compile_plan(
    brief: dict,
    bank: QuestionBank,
    check: bool = True,
    *,
    continuity: str = "independent",
) -> dict:
    """Compile ``brief`` into a plan dict. Raises PlanError on any gap or contradiction."""
    if continuity not in ("independent", "previous-frame"):
        raise PlanError(
            f"continuity must be 'independent' or 'previous-frame' (got {continuity!r})"
        )
    if check:
        gaps = check_brief(brief, bank)
        if gaps:
            raise PlanError("brief has gaps: " + "; ".join(gaps))
    engine_check = str((brief.get("render") or {}).get("engine") or "minimax-h3-image-to-video")
    if continuity == "previous-frame" and engine_check == "minimax-h3-reference-to-video":
        raise PlanError(
            "continuity=previous-frame requires minimax-h3-image-to-video; reference-to-video "
            "uses character reference images instead of a first frame"
        )

    runtime, _max_shot, shots_needed, _max_shots = _resolve_shots_needed(brief)
    durations = _distribute_durations(runtime, shots_needed)
    groups = _build_actions(brief, shots_needed)

    fmt = brief.get("format") or {}
    look = brief.get("look") or {}
    render = brief.get("render") or {}
    words = brief.get("words") or {}
    sound = brief.get("sound") or {}
    characters = brief.get("characters") or []
    beats = (brief.get("story") or {}).get("beats") or {}
    title = str((brief.get("movie") or {}).get("title") or "")

    width, height = _parse_resolution(str(fmt.get("resolution") or "1280x720"))
    requested_width, requested_height = width, height
    fps = int(fmt.get("fps") or 24)
    engine = str(render.get("engine") or "minimax-h3-image-to-video")
    spatial_step = ENGINE_SPATIAL_STEP.get(engine)
    if spatial_step:
        width = max(spatial_step, (width // spatial_step) * spatial_step)
        height = max(spatial_step, (height // spatial_step) * spatial_step)
    aspect_ratio = str(fmt.get("aspect_ratio") or "16:9")
    delivery_width, delivery_height = delivery_resolution(width, height, aspect_ratio)
    base_seed = int(render.get("seed") if render.get("seed") is not None else 1234)

    shots: list[dict] = []
    for index, group in enumerate(groups):
        shot_id = f"s{index + 1:02d}"
        action = " ".join(text for text, _beat in group)
        beat_ids = sorted({beat for _text, beat in group})
        beat_text = " ".join(
            " ".join(_split_sentences(beats.get(BEAT_ORDER[b], ""))) for b in beat_ids
        )
        scene = beat_ids[0] + 1
        shot = _compile_shot(
            brief=brief,
            shot_id=shot_id,
            order=index + 1,
            scene=scene,
            duration=durations[index],
            action=action,
            beat_text=beat_text,
            look=look,
            characters=characters,
            width=width,
            height=height,
            fps=fps,
            engine=engine,
            seed=base_seed + index,
        )
        shots.append(shot)

    shot_contracts = (brief.get("story") or {}).get("shot_contracts")
    if shot_contracts is not None:
        if not isinstance(shot_contracts, dict):
            raise PlanError("story.shot_contracts must be a mapping of shot id to contract")
        from minimax_movies.contracts import validate_shot_contract
        from minimax_movies.errors import ContractError

        shot_ids = {str(s["id"]) for s in shots}
        for contract_key, contract in shot_contracts.items():
            key = str(contract_key)
            if key not in shot_ids:
                raise PlanError(f"story.shot_contracts references unknown shot {key!r}")
            try:
                normalized = validate_shot_contract(contract, key)
            except ContractError as exc:
                raise PlanError(str(exc), key) from exc
            shots[int(key[1:]) - 1]["contract"] = normalized

    motion_contracts = (brief.get("story") or {}).get("motion_contracts")
    if motion_contracts is not None:
        if not isinstance(motion_contracts, dict):
            raise PlanError("story.motion_contracts must be a mapping of shot id to motion contract")
        from minimax_movies.motion import motion_contract_clause, validate_motion_contract

        shot_ids = {str(s["id"]) for s in shots}
        for contract_key, contract in motion_contracts.items():
            key = str(contract_key)
            if key not in shot_ids:
                raise PlanError(f"story.motion_contracts references unknown shot {key!r}")
            try:
                normalized = validate_motion_contract(contract, key)
            except ContractError as exc:
                raise PlanError(str(exc), key) from exc
            shot = shots[int(key[1:]) - 1]
            shot["motion_contract"] = normalized
            clause = motion_contract_clause(normalized)
            if clause:
                if clause not in shot["prompt"]:
                    shot["prompt"] = shot["prompt"].rstrip(".") + ". " + clause
                if clause not in shot["motion"]:
                    shot["motion"] = shot["motion"].rstrip(".") + ". " + clause

    plan_extras: dict = {}
    emotional_curve = (brief.get("story") or {}).get("emotional_curve")
    if emotional_curve is not None:
        from minimax_movies.emotion import validate_emotion_curve

        try:
            plan_extras["emotional_curve"] = validate_emotion_curve(emotional_curve)
        except ContractError as exc:
            raise PlanError(str(exc)) from exc

    render = brief.get("render") or {}
    if "finishing" in render:
        from minimax_movies.errors import FinishingError
        from minimax_movies.finishing import validate_finishing_config

        try:
            plan_extras["finishing"] = validate_finishing_config(render.get("finishing"))
        except FinishingError as exc:
            raise PlanError(str(exc)) from exc
    if "qa_gates" in render:
        plan_extras["qa_gates"] = list(render.get("qa_gates") or [])

    if continuity == "previous-frame":
        for index, shot in enumerate(shots):
            if index > 0:
                shot["continue_from"] = shots[index - 1]["id"]

    # map sfx to shots by keyword overlap, falling back to round-robin order
    sfx_list = [str(s) for s in (sound.get("sfx") or [])]
    for sfx_index, sfx in enumerate(sfx_list):
        scores = [_score(sfx, shot["action"]) for shot in shots]
        best = max(range(len(shots)), key=lambda i: (scores[i], -i))
        target_index = best if scores[best] > 0 else sfx_index % len(shots)
        shots[target_index]["audio"]["sfx"].append(sfx)

    # map dialogue lines to shots by shot_hint overlap, falling back to order
    dialogue_list = words.get("dialogue") or []
    known_lower = {
        str(c.get("name", "")).lower(): str(c.get("name"))
        for c in characters
        if isinstance(c, dict) and c.get("name")
    }
    for dialogue_index, line in enumerate(dialogue_list):
        if not isinstance(line, dict):
            continue
        speaker_raw = str(line.get("speaker") or "")
        hint = str(line.get("shot_hint") or "")
        scores = [_score(hint, shot["action"]) if hint else 0 for shot in shots]
        best = max(range(len(shots)), key=lambda i: (scores[i], -i))
        target_index = best if scores[best] > 0 else dialogue_index % len(shots)
        shot = shots[target_index]
        if speaker_raw and speaker_raw.lower() not in known_lower:
            raise PlanError(
                f"shot {shot['id']}: unknown character '{speaker_raw}' referenced in dialogue",
                shot["id"],
            )
        speaker = known_lower.get(speaker_raw.lower(), speaker_raw)
        shot["audio"]["dialogue"].append({"speaker": speaker, "line": str(line.get("line") or "")})

    plan = {
        "schema_version": SCHEMA_VERSION,
        "title": title,
        "brief_digest": brief_digest(brief),
        "format": {
            "aspect_ratio": aspect_ratio,
            "resolution": f"{width}x{height}",
            "delivery_resolution": f"{delivery_width}x{delivery_height}",
            "requested_resolution": f"{requested_width}x{requested_height}",
            "fps": fps,
            "target_runtime_seconds": runtime,
        },
        "engine": engine,
        "continuity": continuity,
        "total_duration_seconds": sum(durations),
        "shots": shots,
    }
    plan.update(plan_extras)
    return plan


def plan_yaml(plan: dict) -> str:
    """Canonical YAML serialisation of a plan (stable order, no timestamps)."""
    return yaml.safe_dump(
        plan, sort_keys=False, default_flow_style=False, allow_unicode=True, width=1000
    )


def render_plan_md(plan: dict) -> str:
    """Human-readable storyboard script: header block plus one block per shot."""
    fmt = plan.get("format") or {}
    shots = plan.get("shots") or []
    resolution = fmt.get("resolution")
    delivery = fmt.get("delivery_resolution")
    requested = fmt.get("requested_resolution")
    if delivery and str(delivery) != str(resolution):
        resolution_text = f"{delivery} delivery (rendered {resolution} on 32 px grid)"
    elif requested and str(requested) != str(resolution):
        resolution_text = f"{resolution} (requested {requested}, snapped to 32 px grid)"
    else:
        resolution_text = str(resolution)
    lines: list[str] = []
    lines.append(f"# {plan.get('title') or '(untitled)'} — storyboard script")
    lines.append("")
    lines.append(
        f"Runtime: {plan.get('total_duration_seconds')} s | {fmt.get('aspect_ratio')} | "
        f"{resolution_text} @ {fmt.get('fps')} fps | engine: {plan.get('engine')}"
    )
    lines.append(f"Brief digest: {plan.get('brief_digest')}")
    lines.append(f"Shots: {len(shots)}")
    for shot in shots:
        lines.append("")
        lines.append(
            f"## Shot {shot['id']} — scene {shot['scene']} — {shot['duration_seconds']} s"
        )
        lines.append(f"Action: {shot['action']}")
        lines.append(f"Prompt: {shot['prompt']}")
        lines.append(f"Motion: {shot['motion']}")
        lines.append(f"Camera: {shot['camera']}")
        references = ", ".join(shot.get("references") or []) or "none"
        lines.append(f"References: {references}")
        if shot.get("continue_from"):
            lines.append(f"Continuity: first frame from {shot['continue_from']} final frame")
        for line in shot["audio"].get("dialogue") or []:
            lines.append(f"Dialogue: {line.get('speaker')}: \"{line.get('line')}\"")
        for sfx in shot["audio"].get("sfx") or []:
            lines.append(f"SFX: {sfx}")
        lines.append(f"Music cue: {shot.get('music_cue')}")
        lines.append(f"Seed: {shot['seed']}")
    return "\n".join(lines) + "\n"
