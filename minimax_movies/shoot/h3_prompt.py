"""MiniMax H3 structured prompt grammar builder (e09s01).

Wraps the compiled plan shot into the documented MiniMax H3 prompt structure:

    <Picture 1> instruction line (image-to-video only)
    integrated_multimodal_description: [Shot 1] <style, setting, action, camera, dialogue>
    overall_soundscape: <brief ambience + shot sfx>
    non_diegetic_music: N/A   (the Music 3 bed is mixed separately)

The plan prompt itself is unchanged; this builder runs at graph build time.
"""

from __future__ import annotations

from typing import Any

FULL_REFERENCE_INSTRUCTION = (
    "For the target video, at 0.00 seconds into the target video, "
    "<Picture 1> (from [Shot 1]) is fully referenced."
)
ENGINE_R2V = "minimax-h3-reference-to-video"


def _sentence(text: str) -> str:
    text = str(text or "").strip()
    if not text:
        return ""
    return text if text.endswith((".", "!", "?", "</d>")) else text + "."


def _soundscape_lines(shot: dict[str, Any], sound: dict[str, Any] | None) -> list[str]:
    audio = shot.get("audio") if isinstance(shot.get("audio"), dict) else {}
    brief_sound = sound if isinstance(sound, dict) else {}
    candidates: list[str] = []
    ambience = str(brief_sound.get("ambience") or "").strip()
    if ambience:
        candidates.append(ambience)
    for source in (brief_sound.get("sfx") or [], audio.get("sfx") or []):
        for item in source:
            text = str(item or "").strip()
            if text:
                candidates.append(text)
    sentences: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        key = item.lower().rstrip(".")
        if key in seen:
            continue
        seen.add(key)
        sentences.append(_sentence(item))
    return sentences


def build_h3_prompt(
    shot: dict[str, Any],
    *,
    engine: str,
    sound: dict[str, Any] | None = None,
) -> str:
    """Build the official structured H3 prompt for a plan shot."""
    prompt_text = str(shot.get("prompt") or shot.get("action") or "").strip()
    action = str(shot.get("action") or "").strip()
    camera = str(shot.get("camera") or "").strip()
    motion = str(shot.get("motion") or "").strip()
    audio = shot.get("audio") if isinstance(shot.get("audio"), dict) else {}

    parts: list[str] = [f"[Shot 1] {prompt_text}".strip()]
    if action and action not in prompt_text:
        parts.append(f"Action: {_sentence(action)}")
    if camera:
        parts.append(f"Camera: {_sentence(camera)}")
    if motion and motion != camera:
        parts.append(f"Motion: {_sentence(motion)}")
    for index, line in enumerate(audio.get("dialogue") or [], start=1):
        if not isinstance(line, dict):
            continue
        words = str(line.get("line") or "").strip()
        if not words:
            continue
        speaker = str(line.get("speaker") or f"Speaker {index}").strip()
        parts.append(f"Speaker (S{index}) {speaker} says: <d>[English] {words}</d>")

    soundscape = _soundscape_lines(shot, sound)
    blocks: list[str] = []
    if engine != ENGINE_R2V:
        blocks.append(FULL_REFERENCE_INSTRUCTION)
    blocks.append(f"integrated_multimodal_description: {' '.join(parts)}")
    blocks.append(
        f"overall_soundscape: {' '.join(soundscape) if soundscape else 'N/A'}"
    )
    blocks.append("non_diegetic_music: N/A")
    return "\n\n".join(blocks)
