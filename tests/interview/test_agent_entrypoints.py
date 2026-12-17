"""Guard tests: agent entrypoints route a movie idea to the interview playbook (e01s02)."""

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _read(name):
    return (REPO / name).read_text(encoding="utf-8")


def test_agents_doc_names_the_playbook_as_the_movie_loop_step():
    text = _read("AGENTS.md")
    assert "docs/INTERVIEW_PLAYBOOK.md" in text
    assert "Movie loop" in text or "movie loop" in text
    # step 2 of the loop points at the playbook
    assert "INTERVIEW_PLAYBOOK.md" in text.split("## The movie loop")[1].split("## ")[0]


def test_agents_doc_names_the_question_bank_and_interview_cli():
    text = _read("AGENTS.md")
    assert "specs/product/INTERVIEW_QUESTION_BANK.yaml" in text
    assert "interview next" in text
    assert "brief check" in text


def test_claude_entrypoint_lists_the_playbook():
    text = _read("CLAUDE.md")
    assert "AGENTS.md" in text
    assert "docs/INTERVIEW_PLAYBOOK.md" in text


def test_agents_doc_declares_never_render_before_confirmation():
    text = _read("AGENTS.md")
    assert "Never start a render" in text or "never start a render" in text.lower()
