# e17s01 — Exact-aspect delivery resolution, letterbox framing and ffprobe resolution gate

Epic: e17 (Exact 16:9 delivery framing and expected-line ASR grammar)
Risk: P1

## Story

As the director, I want every finished cut delivered at the exact aspect ratio promised by the
brief, even though MiniMax H3 renders on a 32 px grid, so a 16:9 film ships as 1280x720 instead
of the accidental 1280x704 snap.

## Acceptance criteria

1. `format_policy.py` parses `A:B` aspect ratios, checks exact width/height matches with relative
   tolerance, and derives an exact-aspect delivery resolution by preserving the larger render
   dimension and adjusting the smaller dimension to the nearest even pixel count.
2. The plan compiler keeps `format.resolution` as the 32-grid render resolution and adds
   `format.delivery_resolution`: default 16:9 request 1280x720 renders 1280x704 and delivers
   1280x720; grid-aligned 1024x576 delivers 1024x576; portrait 720x1280 with 9:16 renders
   704x1280 and delivers 720x1280. `plan.md` shows the delivery frame.
3. Assembly resolves the delivery frame from `delivery_resolution` or derives it from the legacy
   plan's render resolution and aspect ratio. Clips are normalized with
   `scale=...:force_original_aspect_ratio=decrease,pad=<delivery>:...`, and title/credits cards
   are generated at the delivery size.
4. The manifest records `framing` (`aspect_ratio`, `render_resolution`, `delivery_resolution`,
   `exact_aspect`, `padded_from_render`).
5. `probe_final` accepts expected width/height and raises `AssembleError` with `expected`/`actual`
   when ffprobe reports a different frame size. Assembly also validates injected probe results and
   removes the final MP4/manifest on an off-aspect frame. An explicit `delivery_resolution` that
   does not match `aspect_ratio` fails closed before assembly.

## Verification Script

1. Run `python -m pytest tests/plan/test_compiler.py tests/assemble/test_delivery_format.py tests/assemble/test_concat.py tests/assemble/test_final_probe.py`.
2. Live proof: assemble `movies/tiny-robot-mars` and confirm final is 1280x720 with manifest
   `framing.delivery_resolution: 1280x720` (recorded in `E17_VERIFY_2026-12-18.md`).
