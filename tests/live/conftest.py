"""Live tests run only when explicitly selected with `-m live`."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _skip_unless_live(request):
    markexpr = request.config.getoption("-m", default="") or ""
    if "live" not in markexpr:
        pytest.skip("live test: run with `python -m pytest -m live`")
