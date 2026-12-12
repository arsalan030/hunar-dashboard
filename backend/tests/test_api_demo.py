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
                 "expenses", "purchases", "balance", "mapping/unmapped", "pnl", "cash",
                 "aging?kind=receivable", "aging?kind=payable", "budget", "approvals"]:
        assert client.get(f"/api/{path}").status_code == 200, path


def test_bad_period_rejected():
    r = client.get("/api/fees?date_from=2026-10-01&date_to=2026-07-01")
    assert r.status_code == 400


def test_frontend_served():
    assert "Management Dashboard" in client.get("/").text


def test_institute_filter_changes_numbers():
    all_ = client.get("/api/overview").json()
    one = client.get("/api/overview?company_ids=2").json()
    assert one["institutes"]["total"] == 1 and one["enrolled"] < all_["enrolled"]
    assert one["income"] < all_["income"]


def test_overview_has_previous_period_deltas():
    o = client.get("/api/overview").json()
    assert o["previous_period"]["date_from"] == "2026-03-01"
    assert o["compare"]["income"]["previous"] > 0


def test_every_drill_kind_returns_rows():
    cases = [
        ("accounts", "bucket_type=income&bucket=Donations"),
        ("lines", "bucket_type=expense&bucket=IT,%20Odoo%20%26%20systems%20(HO)"),
        ("students", "institute_id=2"),
        ("invoices", "institute_id=2&pending=1"),
        ("donations", "category=Corporate%20donors"),
        ("orders", "partner_id=300"),
        ("approvals", "model=purchase.order&state=to_approve"),
        ("open_items", "aging_kind=receivable&bucket=4"),
    ]
    for kind, qs in cases:
        r = client.get(f"/api/drill/{kind}?{qs}&limit=10")
        assert r.status_code == 200, (kind, r.text)
        d = r.json()
        assert d["rows"] and d["total_count"] >= len(d["rows"]) and d["columns"], kind


def test_drill_search_and_paging():
    d = client.get("/api/drill/students?institute_id=2&limit=5&offset=5").json()
    assert len(d["rows"]) == 5
    s = client.get("/api/drill/students?institute_id=2&search=GR-02-00001").json()
    assert s["total_count"] >= 1


def test_unknown_drill_kind_404():
    assert client.get("/api/drill/delete_everything").status_code == 404
