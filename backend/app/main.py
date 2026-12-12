"""THF Management Dashboard API.

Serves the dashboard frontend and JSON endpoints. In live mode every number is
read from Odoo with read-only calls (see odoo_client.READ_METHODS).

Every endpoint takes the same filters: date_from, date_to and company_ids
(comma-separated Odoo company ids; empty = all institutes and Head Office).
"""
from __future__ import annotations

import logging
import secrets
from datetime import date
from functools import lru_cache

import yaml
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from .cache import TTLCache
from .demo import DemoProvider
from .mapping import Mapping
from .query import Q
from .settings import ENV_FILE, ROOT, SHELL_OVERRIDES, get_settings

settings = get_settings()
log = logging.getLogger("uvicorn.error")
log.info("THF dashboard: DATA_MODE=%s, .env %s (%s)", settings.data_mode,
         "loaded from" if ENV_FILE.exists() else "NOT FOUND at", ENV_FILE)
if SHELL_OVERRIDES:
    log.warning("These .env values are overridden by shell environment variables: %s",
                ", ".join(sorted(set(SHELL_OVERRIDES))))
if settings.data_mode == "live":
    _missing = [k for k, v in {"ODOO_URL": settings.odoo_url, "ODOO_DB": settings.odoo_db,
                               "ODOO_LOGIN": settings.odoo_login, "ODOO_API_KEY": settings.odoo_api_key}.items() if not v]
    if _missing:
        log.error("Live mode is missing: %s", ", ".join(_missing))
    else:
        log.info("Live Odoo (read-only): %s, db %s", settings.odoo_url, settings.odoo_db)
security = HTTPBasic(auto_error=False)
DRILL_KINDS = {"accounts", "lines", "students", "invoices", "donations", "orders", "approvals", "open_items"}
RESERVED = {"date_from", "date_to", "company_ids", "offset", "limit", "search"}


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
        return LiveProvider(client, Mapping.load(settings.mapping_file), settings.head_office_company_id,
                            settings.odoo_url)
    return DemoProvider()


def dashboard_config() -> dict:
    path = ROOT / "config" / "dashboard.yaml"
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


cache = TTLCache(settings.cache_ttl)
app = FastAPI(title="THF Management Dashboard", dependencies=[Depends(require_auth)])


def get_q(date_from: date | None = Query(None, description="Start date (YYYY-MM-DD)"),
          date_to: date | None = Query(None, description="End date (YYYY-MM-DD)"),
          company_ids: str | None = Query(None, description="Comma-separated company ids")) -> Q:
    p = _cached("meta")["default_period"]
    df = date_from or date.fromisoformat(p["date_from"])
    dt = date_to or date.fromisoformat(p["date_to"])
    cids = None
    if company_ids:
        try:
            cids = tuple(sorted({int(x) for x in company_ids.split(",") if x.strip()})) or None
        except ValueError:
            raise HTTPException(400, "company_ids must be comma-separated integers")
    try:
        return Q(df, dt, cids)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _cached(name: str, *args):
    prov = provider()
    key = (prov.mode, name) + tuple(a.key() if isinstance(a, Q) else a for a in args)
    return cache.get_or_set(key, lambda: getattr(prov, name)(*args))


def _delta(cur, prev):
    if cur is None or prev is None:
        return None
    return {"previous": prev, "change": (cur - prev) / abs(prev) if prev else None}


@app.get("/api/meta")
def meta():
    return {**_cached("meta"), "read_only": True, "config": dashboard_config()}


@app.get("/api/overview")
def overview(q: Q = Depends(get_q)):
    prev = q.previous()
    s, s_p = _cached("strength", q), _cached("strength", prev)
    f, f_p = _cached("fees", q), _cached("fees", prev)
    inc, inc_p = _cached("income", q), _cached("income", prev)
    exp, exp_p = _cached("expenses", q), _cached("expenses", prev)
    bal = _cached("balance", q.dt, q.cids)
    staff = _cached("staff", q.cids)
    passouts = _cached("passouts", q.cids)
    appr = _cached("approvals", q.cids)
    home = Mapping.load(settings.mapping_file).data.get("students", {}).get("home_city", "Karachi")
    rows = s["institutes"]
    seats = sum(r["seats"] for r in rows)
    enrolled = sum(r["enrolled"] for r in rows)
    enrolled_p = sum(r["enrolled"] for r in s_p["institutes"])
    surplus, surplus_p = inc["total"] - exp["total"], inc_p["total"] - exp_p["total"]
    return {
        "period": q.as_dict(), "previous_period": prev.as_dict(),
        "institutes": {"total": len(rows),
                       "home": sum(1 for r in rows if (r.get("city") or "").lower() == home.lower()),
                       "outstation": sum(1 for r in rows if (r.get("city") or "").lower() != home.lower())},
        "seats": seats, "enrolled": enrolled, "fill_rate": enrolled / seats if seats else None,
        "passouts": passouts["total"], "staff": staff,
        "income": inc["total"], "expenses": exp["total"], "surplus": surplus,
        "surplus_margin": surplus / inc["total"] if inc["total"] else None,
        "salaries_share": exp["salaries"] / exp["total"] if exp["total"] else None,
        "fees_collected": f["totals"]["collected"],
        "fees_pending": f["totals"]["pending"], "recovery": f["totals"]["recovery"],
        "funds_raised": inc.get("funds_national", 0) + inc.get("funds_international", 0),
        "net_assets": bal["net_assets"], "free_cash": bal["free_cash"], "runway_months": bal["runway_months"],
        "approvals_waiting": appr["total"],
        "compare": {
            "enrolled": _delta(enrolled, enrolled_p), "income": _delta(inc["total"], inc_p["total"]),
            "expenses": _delta(exp["total"], exp_p["total"]), "surplus": _delta(surplus, surplus_p),
            "fees_collected": _delta(f["totals"]["collected"], f_p["totals"]["collected"]),
            "fees_pending": _delta(f["totals"]["pending"], f_p["totals"]["pending"]),
            "recovery": _delta(f["totals"]["recovery"], f_p["totals"]["recovery"]),
            "funds_raised": _delta(inc.get("funds_national", 0) + inc.get("funds_international", 0),
                                   inc_p.get("funds_national", 0) + inc_p.get("funds_international", 0)),
        },
        "notes": s["notes"] + f["notes"] + inc["notes"] + exp["notes"] + passouts["notes"],
    }


@app.get("/api/strength")
def strength(q: Q = Depends(get_q)):
    return _cached("strength", q)


@app.get("/api/fees")
def fees(q: Q = Depends(get_q)):
    return _cached("fees", q)


@app.get("/api/income")
def income(q: Q = Depends(get_q)):
    return _cached("income", q)


@app.get("/api/monthly")
def monthly(q: Q = Depends(get_q)):
    return _cached("monthly", q)


@app.get("/api/institute-net")
def institute_net(q: Q = Depends(get_q)):
    return _cached("institute_net", q)


@app.get("/api/trend/{company_id}")
def trend(company_id: int, q: Q = Depends(get_q)):
    return _cached("trend", company_id, q.dt)


@app.get("/api/expenses")
def expenses(q: Q = Depends(get_q)):
    return _cached("expenses", q)


@app.get("/api/purchases")
def purchases(q: Q = Depends(get_q)):
    return _cached("purchases", q)


@app.get("/api/pnl")
def pnl(q: Q = Depends(get_q)):
    return _cached("pnl", q)


@app.get("/api/balance")
def balance(q: Q = Depends(get_q), as_of: date | None = Query(None, description="Balance sheet date")):
    return _cached("balance", as_of or q.dt, q.cids)


@app.get("/api/cash")
def cash(q: Q = Depends(get_q)):
    return _cached("cash", q)


@app.get("/api/aging")
def aging(q: Q = Depends(get_q), kind: str = Query("receivable", pattern="^(receivable|payable)$")):
    return _cached("aging", q.dt, q.cids, kind)


@app.get("/api/budget")
def budget(q: Q = Depends(get_q)):
    return _cached("budget", q)


@app.get("/api/approvals")
def approvals(q: Q = Depends(get_q)):
    return _cached("approvals", q.cids)


@app.get("/api/drill/{kind}")
def drill(kind: str, request: Request, q: Q = Depends(get_q),
          offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500), search: str = ""):
    if kind not in DRILL_KINDS:
        raise HTTPException(404, f"Unknown drill kind: {kind}")
    params = {k: v for k, v in request.query_params.items() if k not in RESERVED}
    try:
        prov = provider()
        key = (prov.mode, "drill", kind, tuple(sorted(params.items())), q.key(), offset, limit, search)
        return cache.get_or_set(key, lambda: prov.drill(kind, params, q, offset, limit, search))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/mapping/unmapped")
def unmapped(q: Q = Depends(get_q)):
    if provider().mode != "live":
        return {"income": [], "expenses": [], "notes": ["Only available in live mode."]}
    return _cached("unmapped", q)


@app.post("/api/cache/clear")
def clear_cache():
    cache.clear()
    return {"cleared": True}


FRONTEND = ROOT / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND / "index.html")
