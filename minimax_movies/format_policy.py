"""Delivery framing policy: exact aspect-ratio delivery resolution (e17).

The MiniMax H3 sampler only accepts render dimensions on a 32 px grid, so a 16:9 request such as
1280x720 snaps to 1280x704 for rendering. Delivery must still be exact 16:9: this module derives
the exact-aspect delivery frame (1280x720 for a 1280x704 16:9 render) so assembly letterboxes
render clips/cards to the requested aspect and never ships an off-aspect frame.
"""

from __future__ import annotations

import re

_RATIO_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$")


def parse_aspect_ratio(text: object) -> tuple[float, float] | None:
    """Parse an ``A:B`` aspect ratio; return None when absent or malformed."""
    match = _RATIO_RE.match(str(text or ""))
    if not match:
        return None
    a, b = float(match.group(1)), float(match.group(2))
    if a <= 0 or b <= 0:
        return None
    return a, b


def aspect_matches(width: int, height: int, aspect_ratio: object) -> bool:
    """True when width/height exactly matches the declared aspect ratio (relative tolerance)."""
    ratio = parse_aspect_ratio(aspect_ratio)
    if ratio is None or width <= 0 or height <= 0:
        return False
    a, b = ratio
    lhs = float(width) * b
    rhs = float(height) * a
    return abs(lhs - rhs) <= 1e-6 * max(lhs, rhs, 1.0)


def _even(value: float) -> int:
    rounded = int(round(value))
    if rounded % 2:
        rounded += 1
    return max(2, rounded)


def delivery_resolution(width: int, height: int, aspect_ratio: object) -> tuple[int, int]:
    """Return an exact-aspect delivery frame derived from a render resolution.

    If the render resolution already matches the declared aspect ratio it is returned unchanged.
    Otherwise the larger dimension is preserved and the smaller dimension is adjusted to the
    exact aspect ratio, rounded to an even pixel count. Malformed aspect ratios leave the render
    resolution unchanged (assembly still validates format.aspect_ratio before use).
    """
    ratio = parse_aspect_ratio(aspect_ratio)
    if ratio is None or width <= 0 or height <= 0:
        return int(width), int(height)
    if aspect_matches(width, height, aspect_ratio):
        return int(width), int(height)
    a, b = ratio
    if width >= height:
        return int(width), _even(width * b / a)
    return _even(height * a / b), int(height)
