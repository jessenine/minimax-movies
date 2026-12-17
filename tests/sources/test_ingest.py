"""Source intake: copy local files / download links into sources/ with a manifest (e01s03 t02)."""

import copy
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from minimax_movies.brief import check_brief, load_brief, set_path
from minimax_movies.interview.question_bank import load_question_bank
from minimax_movies.sources import intake
from minimax_movies.sources.intake import ingest

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "examples" / "briefs" / "tiny-robot.yaml"

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload"
WAV_BYTES = b"RIFF\x24\x00\x00\x00WAVE" + b"fake-wav-payload"
MP3_BYTES = b"ID3" + b"fake-mp3-payload"


@pytest.fixture(scope="module")
def bank():
    return load_question_bank()


class _Server:
    def __init__(self):
        self.hits = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.hits[self.path] = outer.hits.get(self.path, 0) + 1
                payloads = {
                    "/mood.png": PNG_BYTES,
                    "/narr.mp3": MP3_BYTES,
                }
                data = payloads.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):  # silence
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(scope="module")
def http_server():
    srv = _Server()
    yield srv
    srv.close()


@pytest.fixture()
def movie(tmp_path, http_server):
    """A movie dir with a confirmed example brief pointing at local files and live URLs."""
    refs = tmp_path / "refs"
    refs.mkdir()
    (refs / "style.png").write_bytes(PNG_BYTES)
    (refs / "pip.png").write_bytes(PNG_BYTES + b"-pip")
    (refs / "pip.wav").write_bytes(WAV_BYTES)
    (refs / "theme.mp3").write_bytes(MP3_BYTES)

    movie_dir = tmp_path / "movie"
    movie_dir.mkdir()
    b = load_brief(EXAMPLE)
    b = copy.deepcopy(b)
    set_path(b, "look.reference_files", [str(refs / "style.png"), http_server.url("/mood.png")])
    set_path(b, "characters[0].reference_files", [str(refs / "pip.png")])
    set_path(b, "characters[0].voice_sample", str(refs / "pip.wav"))
    set_path(b, "words.narration", {
        "enabled": True,
        "voice": "warm",
        "language": "en",
        "lines": [],
        "voice_sample": http_server.url("/narr.mp3"),
    })
    set_path(b, "sound.music.reference_audio", str(refs / "theme.mp3"))
    from minimax_movies.brief import write_brief

    write_brief(movie_dir / "brief.yaml", b)
    return movie_dir


def _manifest(movie_dir):
    import json

    return json.loads((movie_dir / "sources" / "manifest.json").read_text(encoding="utf-8"))


def test_ingest_writes_manifest_files_hashes_and_roles(movie, http_server):
    entries = ingest(movie)
    assert len(entries) == 6
    manifest = _manifest(movie)
    assert manifest["schema_version"] == 1
    assert [e["id"] for e in manifest["sources"]] == [f"src-{i:03d}" for i in range(1, 7)]
    assert [e["role"] for e in manifest["sources"]] == [
        "style_ref",
        "style_ref",
        "character_ref",
        "character_voice",
        "narration_voice",
        "music_ref",
    ]

    by_origin = {e["origin"]: e for e in manifest["sources"]}
    for entry in manifest["sources"]:
        assert entry["status"] == "ingested", entry
        local = movie / entry["local"]
        assert entry["local"].startswith("sources/")
        assert local.is_file(), entry["local"]
        data = local.read_bytes()
        assert entry["sha256"] == hashlib.sha256(data).hexdigest()
        assert entry["size_bytes"] == len(data)
        assert entry["kind"] in ("image", "audio")

    url_entry = by_origin[http_server.url("/mood.png")]
    assert url_entry["kind"] == "image"
    assert (movie / url_entry["local"]).read_bytes() == PNG_BYTES
    assert by_origin[http_server.url("/narr.mp3")]["kind"] == "audio"
    assert by_origin[str(movie.parent / "refs" / "pip.wav")]["role"] == "character_voice"
    assert by_origin[str(movie.parent / "refs" / "pip.wav")]["character"] == "Pip"

    brief = load_brief(movie / "brief.yaml")
    assert brief["sources"] == manifest["sources"]


def test_ingested_brief_passes_the_gate(movie, bank):
    ingest(movie)
    brief = load_brief(movie / "brief.yaml")
    assert check_brief(brief, bank) == []


def test_rerun_is_idempotent_and_does_not_redownload(movie, http_server):
    first = ingest(movie)
    hits_before = dict(http_server.hits)
    manifest_before = (movie / "sources" / "manifest.json").read_text(encoding="utf-8")

    second = ingest(movie)
    assert second == first
    assert (movie / "sources" / "manifest.json").read_text(encoding="utf-8") == manifest_before
    assert dict(http_server.hits) == hits_before  # no re-download


def test_changed_local_file_is_reingested_with_same_id(movie, monkeypatch):
    monkeypatch.setattr(intake, "LARGE_THRESHOLD_BYTES", 50 * 1024 * 1024)
    first = ingest(movie)
    entry = next(e for e in first if e["role"] == "character_ref")
    refs_pip = movie.parent / "refs" / "pip.png"
    refs_pip.write_bytes(PNG_BYTES + b"-pip-v2")
    second = ingest(movie)
    updated = next(e for e in second if e["origin"] == entry["origin"])
    assert updated["id"] == entry["id"]
    assert updated["sha256"] != entry["sha256"]
    assert (movie / updated["local"]).read_bytes() == PNG_BYTES + b"-pip-v2"


def test_large_source_gets_a_note(movie, monkeypatch):
    monkeypatch.setattr(intake, "LARGE_THRESHOLD_BYTES", 4)
    entries = ingest(movie)
    assert all("large" in (e.get("note") or "") for e in entries if e["status"] == "ingested")
