"""API tests that never touch the LLM."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

import arena.api as api  # noqa: E402

client = TestClient(api.app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_unknown_run_is_404():
    assert client.get("/runs/does-not-exist").status_code == 404
    assert client.post("/runs/does-not-exist/approve", json={"approved": True}).status_code == 404


def test_start_validates_input():
    assert client.post("/runs", json={"rounds": 0}).status_code == 422
    assert client.post("/runs", json={"rounds": 5, "approve": "maybe"}).status_code == 422


def test_start_without_model_config_is_400(monkeypatch):
    def boom():
        raise RuntimeError("no model")

    monkeypatch.setattr(api.manager, "llm_factory", boom)  # never start a real run in tests
    r = client.post("/runs", json={"rounds": 2})
    assert r.status_code == 400 and "model not configured" in r.json()["detail"]