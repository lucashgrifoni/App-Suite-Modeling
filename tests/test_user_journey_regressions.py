"""Regressions from the public CLI, web and local start flows."""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from otm_api.main import app
from otm_core_schema import BLANK_DOCUMENT_YAML, load_document_from_yaml_path

ROOT = Path(__file__).resolve().parents[1]


def test_risk_pdf_keeps_similar_component_names_distinct():
    pypdf = pytest.importorskip("pypdf")
    doc = load_document_from_yaml_path(ROOT / "examples" / "minimal.otm.yaml").model_dump(mode="json")
    doc["metadata"]["title"] = "Café & 東京"
    doc["components"][1]["name"] = "API 東京"
    doc["components"][2]["name"] = "API 大阪"
    response = TestClient(app).post("/v1/reports", json={"document": doc, "run_analysis": True, "output_format": "pdf"})
    assert response.status_code == 200
    reader = pypdf.PdfReader(BytesIO(response.content))
    text = " ".join(" ".join(page.extract_text().split()) for page in reader.pages)
    assert "Café & 東京" in text
    assert "API 東京" in text and "API 大阪" in text
    assert reader.metadata.title == "Café & 東京"
    assert reader.get_destination_page_number(reader.outline[1]) == 1


def test_blank_document_does_not_prescribe_validating_a_directory(tmp_path):
    path = tmp_path / "meu modelo.yaml"
    path.write_text(BLANK_DOCUMENT_YAML, encoding="utf-8")
    assert not load_document_from_yaml_path(path).metadata.summary
    response = TestClient(app).post("/v1/models")
    assert response.status_code == 201
    assert not response.json()["document"]["metadata"].get("summary")


@pytest.mark.parametrize(("api_status", "web_status", "expected"), [(3, None, 3), (None, 2, 2), (0, None, 1)])
def test_dev_launcher_propagates_early_exit(monkeypatch, tmp_path, capsys, api_status, web_status, expected):
    from scripts import run_dev

    api, web = Mock(), Mock()
    api.poll.return_value, web.poll.return_value = api_status, web_status
    monkeypatch.setattr(run_dev, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(run_dev, "venv_python", lambda _: Path(__file__))
    monkeypatch.setattr(run_dev, "npm_on_path", lambda: True)
    monkeypatch.setattr(run_dev, "npm_popen", lambda *a, **kw: web)
    monkeypatch.setattr(run_dev.subprocess, "Popen", lambda *a, **kw: api)
    monkeypatch.setattr(run_dev.time, "sleep", lambda _: None)
    assert run_dev.main() == expected
    (api if api_status is None else web).terminate.assert_called_once()
    assert ("5173" if api_status is None else "8000") in capsys.readouterr().err


@pytest.mark.parametrize(("locale", "action"), [("en", "Review the component"), ("pt-BR", "Revise o componente")])
def test_report_localizes_generated_actions_only(locale, action):
    pypdf = pytest.importorskip("pypdf")
    doc = load_document_from_yaml_path(ROOT / "examples" / "minimal.otm.yaml").model_dump(mode="json")
    doc["metadata"]["title"] = "Projeto da Equipa"
    body = {"document": doc, "locale": locale, "run_analysis": True}
    with TestClient(app) as client:
        markdown = client.post("/v1/reports", json=body)
        pdf = client.post("/v1/reports", json={**body, "output_format": "pdf"})
    assert markdown.status_code == pdf.status_code == 200
    cover = pypdf.PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    for content in (markdown.text, cover):
        assert "Projeto da Equipa" in content
        assert action in content
        assert "Rever o componente alvo" not in content
