"""Worker tests never touch the network: vision probes get a failing stub HTTP getter."""

from __future__ import annotations

import pytest

from minimax_movies import vision as base_vision


@pytest.fixture(autouse=True)
def _no_real_vision_probe(monkeypatch):
    def _fail(url, timeout):
        raise OSError(f"vision probe disabled in unit tests: {url}")

    monkeypatch.setattr(base_vision, "_http_get", _fail, raising=False)
