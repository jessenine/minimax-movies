"""Vision backend config validation, probes and doctor warnings (e07s01 t01)."""

from __future__ import annotations

import copy

import pytest

from minimax_movies import vision as base_vision
from minimax_movies.cli import main
from minimax_movies.comfy.workers import load_workers_config


def _run(capsys, *args):
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def _config_with(backends, tmp_path):
    cfg = load_workers_config()
    data = {
        "vision_qa": {
            "backends": backends,
            "verdict_format": "JSON",
            "frames_per_contact_sheet": 5,
        }
    }
    path = tmp_path / "workers.yaml"
    import yaml

    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_chain_carries_url_model_image_cap_timeout_and_kind_for_each_backend():
    backends = base_vision.load_vision_backends()
    assert [b["name"] for b in backends] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    for backend in backends:
        for field in ("name", "kind", "url", "model", "max_images_per_request", "timeout_seconds"):
            assert field in backend, f"{backend.get('name')} missing {field}"
        assert isinstance(backend["max_images_per_request"], int)
        assert 1 <= backend["max_images_per_request"] <= 4
        assert float(backend["timeout_seconds"]) > 0
    kinds = {b["name"]: b["kind"] for b in backends}
    assert kinds["local-deepseek-1214"] == "openai-compatible"
    assert kinds["local-qwen4"] == "openai-compatible"
    assert kinds["jix-omen-ollama"] == "ollama"


def test_loader_rejects_empty_chain():
    with pytest.raises(ValueError):
        base_vision.validate_vision_backends([])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.pop("url"),
        lambda b: b.update(url=""),
        lambda b: b.update(url="ftp://example.invalid/v1"),
        lambda b: b.update(model=""),
        lambda b: b.update(name=""),
        lambda b: b.update(max_images_per_request=0),
        lambda b: b.update(max_images_per_request=5),
        lambda b: b.update(timeout_seconds=0),
    ],
)
def test_loader_rejects_invalid_backend_entries(mutate):
    backends = copy.deepcopy(base_vision.load_vision_backends())
    mutate(backends[0])
    with pytest.raises(ValueError):
        base_vision.validate_vision_backends(backends)


def test_loader_rejects_duplicate_backend_names():
    backends = copy.deepcopy(base_vision.load_vision_backends())
    backends[1]["name"] = backends[0]["name"]
    with pytest.raises(ValueError):
        base_vision.validate_vision_backends(backends)


def test_load_vision_backends_validates_from_config(tmp_path):
    backends = copy.deepcopy(base_vision.load_vision_backends())
    backends[0]["max_images_per_request"] = 9
    path = _config_with(backends, tmp_path)
    with pytest.raises(ValueError):
        base_vision.load_vision_backends(path=path)


def test_probe_vision_backends_marks_each_reachable_or_unreachable_and_continues():
    calls = []

    def fake_get(url, timeout):
        calls.append((url, timeout))
        if "192.168.1.200" in url:
            raise OSError("connection refused")
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen2.5vl:7b"}]}
        return {"data": [{"id": "Qwen4-35B-A3B"}]}

    results = base_vision.probe_vision_backends(get=fake_get)
    assert [r["name"] for r in results] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    assert [r["reachable"] for r in results] == [False, True, True]
    assert "connection refused" in results[0]["detail"]
    assert len(calls) == 3
    assert calls[0][0] == "http://192.168.1.200:8000/v1/models"
    assert calls[1][0] == "http://192.168.1.251:8888/v1/models"
    assert calls[2][0] == "http://192.168.1.215:11434/api/tags"
    assert all(timeout <= 10 for _url, timeout in calls)


def test_probe_vision_backends_reports_missing_model_as_unreachable():
    def fake_get(url, timeout):
        if url.endswith("/api/tags"):
            return {"models": [{"name": "llama3:8b"}]}
        return {"data": [{"id": "something-else"}, {"id": "Qwen4-35B-A3B"}]}

    results = base_vision.probe_vision_backends(get=fake_get)
    by_name = {r["name"]: r for r in results}
    assert by_name["jix-omen-ollama"]["reachable"] is False
    assert by_name["jix-omen-ollama"]["model_present"] is False
    assert by_name["local-qwen4"]["reachable"] is True
    assert by_name["local-qwen4"]["model_present"] is True


def test_doctor_reports_unreachable_vision_backends_as_warnings_and_exits_zero(
    fake_comfy, monkeypatch, capsys
):
    seen = []

    def fake_probe(backends=None, get=None, **kwargs):
        seen.append(backends or base_vision.load_vision_backends())
        return [
            {
                "name": "local-deepseek-1214",
                "reachable": True,
                "model_present": True,
                "detail": "ok",
            },
            {
                "name": "local-qwen4",
                "reachable": False,
                "model_present": False,
                "detail": "connection refused",
            },
            {
                "name": "jix-omen-ollama",
                "reachable": False,
                "model_present": False,
                "detail": "timed out",
            },
        ]

    monkeypatch.setattr(base_vision, "probe_vision_backends", fake_probe)
    code, out, err = _run(
        capsys,
        "doctor",
        "--live",
        "--url",
        fake_comfy.base_url,
        "--overflow-url",
        fake_comfy.base_url + "/down",
    )
    assert code == 0, out + err
    assert len(seen) == 1
    assert [b["name"] for b in seen[0]] == [
        "local-deepseek-1214",
        "local-qwen4",
        "jix-omen-ollama",
    ]
    combined = (out + err).lower()
    assert "vision_qa local-deepseek-1214" in combined
    assert "vision_qa local-qwen4" in combined
    assert "vision_qa jix-omen-ollama" in combined
    assert "warning" in err.lower()
    assert "jix-omen-ollama unreachable" in err.lower()


def test_doctor_offline_reports_vision_backends_offline(capsys):
    code, out, err = _run(capsys, "doctor")
    assert code == 0, out + err
    assert "local-deepseek-1214" in out
    assert "local-qwen4" in out
    assert "jix-omen-ollama" in out
