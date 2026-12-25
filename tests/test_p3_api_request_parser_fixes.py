"""The API leaves uploads and paths to python-multipart and Starlette, and trusts how they read them.

Each request here gets a different answer from the release that carries the fix, so a lock that goes
back to a vulnerable version fails on behaviour and not only on the version number.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from otm_api.main import app  # noqa: E402

_OPENAPI = b"openapi: 3.0.0\ninfo: {title: T, version: '1'}\npaths: {}\n"


def _upload(disposition: bytes) -> int:
    body = b"--x\r\nContent-Disposition: form-data; " + disposition + b"\r\n\r\n" + _OPENAPI + b"\r\n--x--\r\n"
    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    return TestClient(app).post("/v1/imports/openapi", content=body, headers=headers).status_code


def test_an_escaped_backslash_does_not_hide_the_filename() -> None:
    """CVE-2026-154331: a quoted value ending in an escaped backslash swallowed the next parameter."""
    assert _upload(rb'name="file"; filename="a.yaml"') == 200
    assert _upload(rb'name="file"; x="\\"; filename="a.yaml"') == 200
