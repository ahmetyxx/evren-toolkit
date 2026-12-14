"""Web arayuzu duman testi (FastAPI TestClient)."""
from __future__ import annotations

import pytest

pytest.importorskip("httpx")


def test_overview_endpoint():
    from fastapi.testclient import TestClient
    from evren_toolkit.webapp import app

    with TestClient(app) as c:
        r = c.get("/api/overview")
        assert r.status_code == 200
        data = r.json()
        assert "datasets" in data and "disk" in data and "candidates" in data
        assert len(data["candidates"]) >= 3
        assert data["candidates"][0]["score_100"] >= data["candidates"][-1]["score_100"]


def test_index_html():
    from fastapi.testclient import TestClient
    from evren_toolkit.webapp import app

    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "EVREN Dataset Toolkit" in r.text
        assert "cdn" not in r.text.lower()


def test_missing_dataset_404():
    from fastapi.testclient import TestClient
    from evren_toolkit.webapp import app

    with TestClient(app) as c:
        assert c.get("/api/datasets/yok-boyle-bir-sey").status_code == 404
