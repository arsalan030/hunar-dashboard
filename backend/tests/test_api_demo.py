from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_meta_is_demo_and_read_only():
    m = client.get("/api/meta").json()
    assert m["mode"] == "demo" and m["read_only"] is True
    assert len(m["institutes"]) == 18


def test_overview_matches_deck_headlines():
    o = client.get("/api/overview").json()
    assert o["institutes"] == {"total": 18, "home": 11, "outstation": 7}
    assert (o["seats"], o["enrolled"]) == (8117, 5818)
    assert round(o["income"] / 1e7, 2) == 42.54
    assert round(o["expenses"] / 1e7, 2) == 36.53
    assert round(o["fees_pending"] / 1e7, 2) == 1.62


def test_every_endpoint_answers():
    for path in ["strength", "fees", "income", "monthly", "institute-net", "trend/3",
                 "expenses", "purchases", "balance", "mapping/unmapped"]:
        assert client.get(f"/api/{path}").status_code == 200, path


def test_bad_period_rejected():
    r = client.get("/api/fees?date_from=2026-10-01&date_to=2026-07-01")
    assert r.status_code == 400


def test_frontend_served():
    assert "Management Dashboard" in client.get("/").text
