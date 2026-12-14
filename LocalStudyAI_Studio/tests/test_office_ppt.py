from io import BytesIO
from pathlib import Path
import json
import sys
import zipfile

import pytest
from pptx import Presentation
from starlette.testclient import TestClient

STUDIO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO))
from studio_core import office_ppt
from studio_core.web_api import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("LOCALSTUDY_AUTH_TOKEN", raising=False)
    return TestClient(create_app(STUDIO / "web"))


def test_sample_download_is_native_editable_pptx(client):
    response = client.post("/api/office/pptx", json={"mode": "sample"})
    assert response.status_code == 200, response.text[:500]
    assert response.headers["content-type"] == office_ppt.MIME
    assert response.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        assert archive.testzip() is None
    deck = Presentation(BytesIO(response.content))
    assert len(deck.slides) == 5
    assert all(any(shape.has_text_frame and shape.text for shape in slide.shapes) for slide in deck.slides)
    assert deck.core_properties.title == office_ppt.SAMPLE["title"]


def test_structured_model_flow_uses_only_local_calls(client, monkeypatch):
    calls = []
    def local(endpoint, body=None):
        calls.append((endpoint, body))
        if endpoint == "/api/tags":
            return {"models": [
                {"name": "qwen3-vl:4b", "size": 3_000_000_000},
                {"name": "gemma4:cloud", "size": 3_000_000_000},
                {"name": "embeddinggemma:latest", "size": 600_000_000},
            ]}
        if endpoint == "/api/show":
            return {"capabilities": ["completion"]}
        assert endpoint == "/api/chat"
        return {"message": {"content": json.dumps(office_ppt.SAMPLE)}}
    monkeypatch.setattr(office_ppt, "_local", local)
    models = client.get("/api/office/local-models").json()
    assert models == {"models": ["qwen3-vl:4b"]}
    response = client.post("/api/office/pptx", json={
        "mode": "local", "model": "qwen3-vl:4b", "topic": "가상 테스트", "source": "합성 검증 내용",
    })
    assert response.status_code == 200, response.text[:500]
    deck = Presentation(BytesIO(response.content))
    assert len(deck.slides) == 5
    assert deck.core_properties.title == "가상 테스트"
    assert any(shape.has_text_frame and shape.text == "가상 테스트" for shape in deck.slides[0].shapes)
    chat = calls[-1][1]
    assert chat["format"] is office_ppt.SCHEMA and not chat["stream"]
    assert "합성 검증 내용" in chat["messages"][-1]["content"]
    assert all(path in ("/api/tags", "/api/show", "/api/chat") for path, _ in calls)
    before = len(calls)
    rejected = client.post("/api/office/pptx", json={
        "mode": "local", "model": "gemma4:cloud", "topic": "테스트", "source": "합성 자료",
    })
    assert rejected.status_code == 400
    assert [x[0] for x in calls[before:]] == ["/api/tags"]


def test_guard_and_size_limit(client, monkeypatch):
    assert client.post("/api/office/pptx", json={"mode": "local", "topic": "", "source": ""}).status_code == 400
    assert client.post("/api/office/pptx", content=b"B"*33000).status_code == 413
    monkeypatch.setenv("LOCALSTUDY_AUTH_TOKEN", "fixture-token")
    assert client.post("/api/office/pptx", json={"mode": "sample"}).status_code == 401
    assert client.post("/api/office/pptx", json={"mode": "sample"},
                       headers={"Authorization": "Bearer fixture-token"}).status_code == 200


def test_reject_partial_model_output():
    with pytest.raises(office_ppt.InputError):
        office_ppt.clean_deck({"title": "불완전한 초안", "slides": []})
