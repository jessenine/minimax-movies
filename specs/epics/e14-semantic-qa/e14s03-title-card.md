# e14s03 — Keep prompt look metadata off title cards

Epic: e14 (Semantic shot acceptance and delivery hygiene)
Risk: P1

## Story

As the director, I want title and credits cards to carry only audience-facing text so production
prompt metadata (palette/style) never leaks into the finished film.

## Acceptance criteria

1. `title_card_args` renders only the movie title (one drawtext filter); `look.palette` and
   `look.style` are never written to the card filter.
2. `credits_card_args` renders audience-facing credits text only; palette/style are never written
   to the card filter.
3. `assemble_movie` card records and timing are unchanged; existing card duration/probe contract
   still passes.

## Verification Script

1. Run `python -m pytest tests/assemble/test_title_card.py`.
