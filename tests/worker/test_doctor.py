"""Doctor command: offline worker summary and live cruisah smoke (e03s01 t04)."""

from __future__ import annotations

from minimax_movies.cli import main


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_doctor_offline_prints_primary_worker(capsys):
    code, out, err = _run(capsys, "doctor")
    assert code == 0, out + err
    assert "cruisah" in out
    assert "http://cruisah.localdomain:8188" in out
    assert "jix-omen" in out


def test_doctor_live_against_fake_worker(fake_comfy, capsys):
    code, out, err = _run(capsys, "doctor", "--live", "--url", fake_comfy.base_url, "--overflow-url", fake_comfy.base_url)
    assert code == 0, out + err
    assert "0.49.0" in out
    assert "NVIDIA GeForce RTX 3060" in out
    assert "VRAM" in out and "12.0 GB" in out
    assert "nodes" in out.lower() and "9" in out


def test_doctor_live_unreachable_exits_nonzero(capsys):
    code, out, err = _run(capsys, "doctor", "--live", "--url", "http://127.0.0.1:1")
    assert code == 1
    assert "error:" in err
