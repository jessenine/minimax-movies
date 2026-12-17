"""Command line interface: python -m minimax_movies <command>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from minimax_movies.brief import BriefError, check_brief, load_brief, write_brief
from minimax_movies.errors import QaUnavailable, SourceError
from minimax_movies.interview import session
from minimax_movies.interview.question_bank import QuestionBankError, load_question_bank


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minimax_movies",
        description="Movie studio: describe a movie, be interviewed, get a confirmed brief and render it in ComfyUI.",
    )
    sub = parser.add_subparsers(dest="command")

    interview = sub.add_parser("interview", help="run the movie interview")
    isub = interview.add_subparsers(dest="interview_command")

    p_next = isub.add_parser("next", help="show up to 3 open questions with proposed defaults")
    p_next.add_argument("brief", help="path to movies/<slug>/brief.yaml")
    p_next.add_argument("--limit", type=int, default=None, help="max questions (default: bank batch_size)")

    p_answer = isub.add_parser("answer", help="record an answer, or accept the proposed default")
    p_answer.add_argument("brief", help="path to movies/<slug>/brief.yaml")
    p_answer.add_argument("slot", help="slot id / dotted key (e.g. movie.title, characters[0].appearance_anchors)")
    p_answer.add_argument("value", nargs="?", help="answer value (omit with --default)")
    p_answer.add_argument("--default", action="store_true", help="accept the proposed default (source: default)")

    p_summary = isub.add_parser("summary", help="print the creative-contract echo")
    p_summary.add_argument("brief", help="path to movies/<slug>/brief.yaml")

    brief = sub.add_parser("brief", help="brief gate")
    bsub = brief.add_subparsers(dest="brief_command")
    p_check = bsub.add_parser("check", help="validate a brief; exit 1 and list every gap")
    p_check.add_argument("brief", help="path to movies/<slug>/brief.yaml")

    sources = sub.add_parser("sources", help="source material intake (files and links)")
    ssub = sources.add_subparsers(dest="sources_command")
    p_ingest = ssub.add_parser("ingest", help="copy local files / download links into sources/")
    p_ingest.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_drop = ssub.add_parser("drop", help="mark a source dropped so it no longer blocks the brief")
    p_drop.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_drop.add_argument("source_id", help="source id, e.g. src-001")
    p_anchors = ssub.add_parser("anchors", help="propose appearance anchors from character reference images")
    p_anchors.add_argument("movie_dir", help="movie folder containing brief.yaml")
    p_anchors.add_argument("character", help="character name")
    p_anchors.add_argument("--accept", action="store_true", help="write the proposed anchors to the brief")

    return parser


def _load_brief(path: str) -> dict:
    return load_brief(Path(path))


def _interview(args: argparse.Namespace) -> int:
    if args.interview_command is None:
        print("usage: minimax_movies interview {next,answer,summary} <brief>", file=sys.stderr)
        return 2
    bank = load_question_bank()

    if args.interview_command == "next":
        brief = _load_brief(args.brief)
        questions = session.next_questions(brief, bank, limit=args.limit)
        if not questions:
            print(
                "No open questions - the brief is ready for confirmation (interview summary)."
            )
            return 0
        for number, question in enumerate(questions, 1):
            marker = "required" if question.slot.required else "optional"
            print(f"[{number}] {question.instance_id} ({marker})")
            print(f"    question: {question.question}")
            print(f"    why: {question.slot.why}")
            print(f"    default: {question.display_default()}")
        return 0

    if args.interview_command == "answer":
        brief = _load_brief(args.brief)
        if args.default and args.value is not None:
            print("error: give a value or --default, not both", file=sys.stderr)
            return 2
        if not args.default and args.value is None:
            print("error: give a value or --default", file=sys.stderr)
            return 2
        concrete, value, source = session.answer(
            brief, bank, args.slot, raw_value=args.value, use_default=args.default
        )
        write_brief(args.brief, brief)
        print(f"{concrete}: {session.fmt_value(value)} (source: {source})")
        return 0

    if args.interview_command == "summary":
        brief = _load_brief(args.brief)
        print(session.summary(brief, bank))
        return 0

    print(f"error: unknown interview command: {args.interview_command}", file=sys.stderr)
    return 2


def _brief(args: argparse.Namespace) -> int:
    if args.brief_command is None:
        print("usage: minimax_movies brief check <brief>", file=sys.stderr)
        return 2
    if args.brief_command == "check":
        bank = load_question_bank()
        brief = _load_brief(args.brief)
        gaps = check_brief(brief, bank)
        if gaps:
            print(f"brief check failed: {args.brief}")
            for gap in gaps:
                print(f"  - {gap}")
            return 1
        print(f"brief check: ok - {args.brief}")
        return 0
    print(f"error: unknown brief command: {args.brief_command}", file=sys.stderr)
    return 2


def _sources(args: argparse.Namespace) -> int:
    if args.sources_command is None:
        print("usage: minimax_movies sources {ingest,drop,anchors} <movie_dir>", file=sys.stderr)
        return 2
    from minimax_movies.sources import anchors as anchors_mod
    from minimax_movies.sources import intake as intake_mod

    if args.sources_command == "ingest":
        entries = intake_mod.ingest(args.movie_dir)
        unresolved = [e for e in entries if e["status"] == "unresolved"]
        for entry in entries:
            if entry["status"] == "ingested":
                print(
                    f"ingested {entry['id']} {entry['role']} -> {entry['local']} "
                    f"({entry['kind']}, {entry['size_bytes']} bytes)"
                )
            elif entry["status"] == "dropped":
                print(f"dropped  {entry['id']} {entry['origin']}")
            else:
                print(f"unresolved {entry['id']} {entry['origin']}: {entry['reason']}")
        if unresolved:
            print(
                "unresolved sources block the brief gate; fix them or run `sources drop <movie_dir> <id>`",
                file=sys.stderr,
            )
            return 1
        print("sources ingest: ok")
        return 0

    if args.sources_command == "drop":
        entry = intake_mod.drop_source(args.movie_dir, args.source_id)
        print(f"dropped {entry['id']} {entry['origin']}")
        return 0

    if args.sources_command == "anchors":
        proposal = anchors_mod.propose_anchors(args.movie_dir, args.character)
        print(f"anchors for {proposal.character} (backend: {proposal.backend}):")
        for anchor in proposal.anchors:
            print(f"  - {anchor}")
        if args.accept:
            anchors_mod.apply_anchors(
                args.movie_dir, proposal.character, proposal.anchors, proposal.backend
            )
            print("accepted: written to the brief with provenance derived-from-reference")
        return 0

    print(f"error: unknown sources command: {args.sources_command}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits; return the code instead
        code = exc.code
        if code is None:
            return 0
        return int(code) if isinstance(code, int) else 2

    if args.command is None:
        parser.print_help(sys.stderr)
        return 2

    try:
        if args.command == "interview":
            return _interview(args)
        if args.command == "brief":
            return _brief(args)
        if args.command == "sources":
            return _sources(args)
    except (BriefError, QuestionBankError, SourceError, QaUnavailable, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"error: unknown command: {args.command}", file=sys.stderr)
    return 2
