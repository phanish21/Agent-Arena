import pytest


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Tests must never wait on retry back-off delays."""
    monkeypatch.setattr("arena.retry.time.sleep", lambda seconds: None)