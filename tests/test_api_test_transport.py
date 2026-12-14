"""Exercise the actual test transport as well as the resolved CI dependency graph."""

from __future__ import annotations

import re
from pathlib import Path

import pytest


def test_ci_installs_only_the_supported_test_client() -> None:
    lock = (Path(__file__).resolve().parents[1] / "requirements-ci.txt").read_text(encoding="utf-8")
    packages = set(re.findall(r"^([\w.-]+)==", lock, re.MULTILINE))
    assert not packages.intersection({"httpx", "httpcore"})
    assert {"httpx2", "httpcore2"} <= packages


def test_api_requests_use_httpx2() -> None:
    pytest.importorskip("fastapi")
    import httpx2
    from fastapi.testclient import TestClient
    from otm_api.main import app

    with TestClient(app) as client:
        assert isinstance(client, httpx2.Client)
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
