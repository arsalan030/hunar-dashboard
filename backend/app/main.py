"""THF Management Dashboard API.

Serves the dashboard frontend and JSON endpoints. In live mode every number is
read from Odoo with read-only calls (see odoo_client.READ_METHODS).
"""
from __future__ import annotations

import secrets
from datetime import date
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from .cache import TTLCache
from .demo import DemoProvider
from .mapping import Mapping
from .settings import ROOT, get_settings

settings = get_settings()
security = HTTPBasic(auto_error=False)


def require_auth(creds: HTTPBasicCredentials | None = Depends(security)):
    if not settings.dashboard_user:
        return
    ok = creds is not None and secrets.compare_digest(creds.username, settings.dashboard_user) \
        and secrets.compare_digest(creds.password, settings.dashboard_password)
    if not ok:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Basic"})


@lru_cache
def provider():
    if settings.data_mode == "live":
        from .live import LiveProvider
        from .odoo_client import OdooReadOnlyClient
        client = OdooReadOnlyClient(settings.odoo_url, settings.odoo_db, settings.odoo_login, settings.odoo_api_key)
        return LiveProvider(client, Mapping.load(settings.mapping_file), settings.head_office_company_id)
    return DemoProvider()


cache = TTLCache(settings.cache_ttl)
app = FastAPI(title="THF Management Dashboard", dependencies=[Depends(require_auth)])


def _period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    p = provider().meta()["default_period"] if not (date_from and date_to) else None
    df = date_from or date.fromisoformat(p["date_from"])
    dt = date_to or date.fromisoformat(p["date_to"])
    if df > dt:
        raise HTTPException(400, "date_from must be on or before date_to")
    return df, dt


def _cached(name: str, *args):
    prov = provider()
    return cache.get_or_set((prov.mode, name, args), lambda: getattr(prov, name)(*args))


DF = Query(None, description="Start date (YYYY-MM-DD)")
DT = Query(None, description="End date (YYYY-MM-DD)")


@app.get("/api/meta")
def meta():
    return {**_cached("meta"), "read_only": True}


@app.get("/api/overview")
def overview(date_from: date | None = DF, date_to: date | None = DT):
    df, dt = _period(date_from, date_to)
    s = _cached("strength", df, dt)
    f = _cached("fees", df, dt)
    inc = _cached("income", df, dt)
    exp = _cached("expenses", df, dt)
    bal = _cached("balance", dt)
    staff = _cached("staff")
    passouts = _cached("passouts")
    home = Mapping.load(settings.mapping_file).data.get("students", {}).get("home_city", "Karachi")
    rows = s["institutes"]
    seats = sum(r["seats"] for r in rows)
    enrolled = sum(r["enrolled"] for r in rows)
    return {
        "period": {"date_from": df, "date_to": dt},
        "institutes": {"total": len(rows),
                       "home": sum(1 for r in rows if (r.get("city") or "").lower() == home.lower()),
                       "outstation": sum(1 for r in rows if (r.get("city") or "").lower() != home.lower())},
        "seats": seats, "enrolled": enrolled, "fill_rate": enrolled / seats if seats else None,
        "passouts": passouts["total"],
        "staff": staff,
        "income": inc["total"], "expenses": exp["total"], "surplus": inc["total"] - exp["total"],
        "salaries_share": exp["salaries"] / exp["total"] if exp["total"] else None,
        "fees_pending": f["totals"]["pending"], "recovery": f["totals"]["recovery"],
        "net_assets": bal["net_assets"], "runway_months": bal["runway_months"],
        "notes": s["notes"] + f["notes"] + inc["notes"] + exp["notes"] + passouts["notes"],
    }


@app.get("/api/strength")
def strength(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("strength", *_period(date_from, date_to))


@app.get("/api/fees")
def fees(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("fees", *_period(date_from, date_to))


@app.get("/api/income")
def income(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("income", *_period(date_from, date_to))


@app.get("/api/monthly")
def monthly(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("monthly", *_period(date_from, date_to))


@app.get("/api/institute-net")
def institute_net(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("institute_net", *_period(date_from, date_to))


@app.get("/api/trend/{company_id}")
def trend(company_id: int, date_to: date | None = DT):
    _, dt = _period(None, date_to) if date_to is None else (date_to, date_to)
    return _cached("trend", company_id, dt)


@app.get("/api/expenses")
def expenses(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("expenses", *_period(date_from, date_to))


@app.get("/api/purchases")
def purchases(date_from: date | None = DF, date_to: date | None = DT):
    return _cached("purchases", *_period(date_from, date_to))


@app.get("/api/balance")
def balance(as_of: date | None = Query(None, description="Balance sheet date")):
    return _cached("balance", as_of or _period(None, None)[1])


@app.get("/api/mapping/unmapped")
def unmapped(date_from: date | None = DF, date_to: date | None = DT):
    prov = provider()
    if prov.mode != "live":
        return {"income": [], "expenses": [], "notes": ["Only available in live mode."]}
    return _cached("unmapped", *_period(date_from, date_to))


@app.post("/api/cache/clear")
def clear_cache():
    cache.clear()
    return {"cleared": True}


FRONTEND = ROOT / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND / "index.html")
