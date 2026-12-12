"""Live provider: computes every dashboard figure from Odoo with read-only calls.

Model and field names come from the THF Odoo 17 custom modules
(lcl_sms, sms_ext, hammad_customization, account_approval_hunar, ...).
Only posted journal entries and confirmed orders are counted.

Every public method takes a Q (period + institute filter). Every figure the UI
shows can be opened with drill(), which returns the underlying Odoo records with
a link to open each one in Odoo.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from .mapping import Mapping
from .odoo_client import OdooError, OdooReadOnlyClient
from .query import Q

INCOME_TYPES = ["income", "income_other"]
EXPENSE_TYPES = ["expense", "expense_depreciation", "expense_direct_cost"]
ASSET_TYPES = ["asset_receivable", "asset_cash", "asset_current", "asset_non_current",
               "asset_prepayments", "asset_fixed"]
LIAB_TYPES = ["liability_payable", "liability_credit_card", "liability_current", "liability_non_current"]
EQUITY_TYPES = ["equity", "equity_unaffected"]
PNL_SECTIONS = [("Income", INCOME_TYPES, -1), ("Cost of revenue", ["expense_direct_cost"], 1),
                ("Operating expenses", ["expense"], 1), ("Depreciation", ["expense_depreciation"], 1)]
SLABS = [(0, 10_000, "0 – 10,000"), (10_000, 20_000, "10,001 – 20,000"),
         (20_000, 30_000, "20,001 – 30,000"), (30_000, 40_000, "30,001 – 40,000"),
         (40_000, 50_000, "40,001 – 50,000"), (50_000, float("inf"), "Above 50,000")]
AGING = [(None, 0, "Not due"), (1, 30, "1–30 days"), (31, 60, "31–60 days"),
         (61, 90, "61–90 days"), (91, None, "Over 90 days")]

# Custom approval states found in the THF modules
MOVE_WAITING = {"waitingfirstapproval": "Waiting first approval", "waitingfinalapproval": "Waiting final approval",
                "waiting_for_HOD_HR": "Salary: waiting HOD HR", "waiting_for_HOD_Finance": "Salary: waiting HOD Finance",
                "waiting_for_CEO": "Salary: waiting CEO"}
PO_WAITING = {"to_approve": "PO to approve", "waiting_approval": "PO waiting approval"}
PR_WAITING = {"to_approve": "Request to approve", "wait_approval": "Request waiting approval",
              "partial_approve": "Request partly approved"}
MOVE_TYPES = {"entry": "Journal entries & payments", "in_invoice": "Vendor bills", "out_invoice": "Invoices",
              "in_refund": "Vendor refunds", "out_refund": "Credit notes"}


def _m2o_id(v):
    return v[0] if isinstance(v, (list, tuple)) and v else (v or None)


def _m2o_name(v):
    return v[1] if isinstance(v, (list, tuple)) and len(v) > 1 else None


def _month_key(group: dict, field: str = "date") -> str:
    rng = (group.get("__range") or {}).get(f"{field}:month")
    if rng and rng.get("from"):
        return rng["from"][:7]
    return datetime.strptime(group[f"{field}:month"], "%B %Y").strftime("%Y-%m")


def _months_between(df: date, dt: date) -> list[str]:
    out, cur = [], df.replace(day=1)
    while cur <= dt:
        out.append(cur.strftime("%Y-%m"))
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


def _month_range(m: str) -> tuple[date, date]:
    start = date.fromisoformat(m + "-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return start, end


def _slab_index(residual: float) -> int | None:
    if residual <= 0:
        return None
    for i, (lo, hi, _) in enumerate(SLABS):
        if residual <= hi:
            return i
    return len(SLABS) - 1


def _aging_index(days: int) -> int:
    for i, (lo, hi, _) in enumerate(AGING):
        if (lo is None or days >= lo) and (hi is None or days <= hi):
            return i
    return len(AGING) - 1


class LiveProvider:
    mode = "live"

    def __init__(self, client: OdooReadOnlyClient, mapping: Mapping, head_office_id: int, odoo_url: str = ""):
        self.odoo = client
        self.map = mapping
        self.ho = head_office_id
        self.url = (odoo_url or getattr(client, "url", "")).rstrip("/")
        self._companies: list[dict] | None = None
        self._accounts: dict[int, dict] = {}
        self._fields: dict[str, set[str]] = {}

    # -- helpers ------------------------------------------------------------------------
    def _link(self, model: str, rid: int | None) -> str | None:
        if not rid or not self.url:
            return None
        return f"{self.url}/web#id={rid}&model={model}&view_type=form"

    def _has_fields(self, model: str, wanted: list[str]) -> list[str]:
        if model not in self._fields:
            try:
                self._fields[model] = set(self.odoo.fields_get(model, ["type"]).keys())
            except OdooError:
                self._fields[model] = set()
        have = self._fields[model]
        return [f for f in wanted if f in have] if have else wanted

    @staticmethod
    def _cdom(cids, field: str = "company_id") -> list:
        return [(field, "in", list(cids))] if cids else []

    def companies(self) -> list[dict]:
        if self._companies is None:
            self.odoo.enable_all_companies()
            rows = self.odoo.search_read("res.company", [], ["name", "city", "parent_id"])
            region_of = {}
            try:
                for line in self.odoo.search_read("op.region.line", [], ["region_id", "institute_id"]):
                    if line.get("institute_id"):
                        region_of[_m2o_id(line["institute_id"])] = _m2o_name(line["region_id"])
            except OdooError:
                pass
            for r in rows:
                r["region"] = region_of.get(r["id"]) or r.get("city") or "Unassigned"
            self._companies = rows
        return self._companies

    def institutes(self, cids=None) -> list[dict]:
        return [c for c in self.companies() if c["id"] != self.ho and (not cids or c["id"] in cids)]

    def _company_name(self, cid) -> str:
        return next((c["name"] for c in self.companies() if c["id"] == cid), str(cid))

    def _account_info(self, ids: list[int]) -> dict[int, dict]:
        missing = [i for i in ids if i and i not in self._accounts]
        if missing:
            for a in self.odoo.search_read("account.account", [("id", "in", missing)],
                                           ["code", "name", "account_type"],
                                           context={"active_test": False}):
                self._accounts[a["id"]] = a
        return {i: self._accounts.get(i, {"id": i, "code": "", "name": "?", "account_type": ""}) for i in ids}

    def _line_domain(self, df: date | None, dt: date, cids=None, types: list[str] | None = None,
                     extra: list | None = None) -> list:
        d = [("parent_state", "=", "posted"), ("date", "<=", dt.isoformat())]
        if df:
            d.append(("date", ">=", df.isoformat()))
        if types:
            d.append(("account_id.account_type", "in", types))
        return d + self._cdom(cids) + (extra or [])

    def _lines(self, q: Q | None, types: list[str], groupby: list[str], dt: date | None = None,
               cids=None, extra: list | None = None, fields: list[str] | None = None) -> list[dict]:
        df = q.df if q else None
        dt = dt or q.dt
        cids = cids if cids is not None else (q.cids if q else None)
        return self.odoo.read_group("account.move.line", self._line_domain(df, dt, cids, types, extra),
                                    fields or ["balance:sum"], groupby)

    def _fallback(self, key: str) -> str:
        raw = self.map.data.get(f"{key}_fallback")
        if raw:
            return raw
        return "Other income" if key == "income_sources" else "Other expenses"

    # -- meta -------------------------------------------------------------------------------
    def meta(self) -> dict:
        today = date.today()
        fy_start = date(today.year if today.month >= 7 else today.year - 1, 7, 1)
        return {
            "mode": self.mode,
            "odoo_url": self.url,
            "head_office": {"id": self.ho, "name": self._company_name(self.ho)},
            "fiscal_year_start_month": 7,
            "default_period": {"date_from": fy_start.isoformat(), "date_to": today.isoformat()},
            "institutes": [{"id": c["id"], "name": c["name"], "region": c["region"], "city": c.get("city")}
                           for c in self.institutes()],
        }

    # -- students ---------------------------------------------------------------------------
    def _batch_overlap(self, q: Q, prefix: str = "batch_id") -> list:
        return [(f"{prefix}.start_date", "<=", q.dt.isoformat()), (f"{prefix}.end_date", ">=", q.df.isoformat())]

    def strength(self, q: Q) -> dict:
        notes = []
        enrolled = defaultdict(int)
        dom = self._batch_overlap(q) + [("institute_id", "!=", False)] + self._cdom(q.cids, "institute_id")
        for g in self.odoo.read_group("op.student", dom, ["institute_id"], ["institute_id"]):
            enrolled[_m2o_id(g["institute_id"])] = g["__count"]
        seats = defaultdict(float)
        try:
            cap = self._batch_overlap(q, "batch") + self._cdom(q.cids, "institute")
            for g in self.odoo.read_group("sitting.capacity", cap, ["sitting_capacity:sum"], ["institute"]):
                seats[_m2o_id(g["institute"])] = g["sitting_capacity"] or 0
        except OdooError as e:
            notes.append(f"Seats unavailable: {e}")
        fees = self._fee_groups(q)
        rows = []
        for c in self.institutes(q.cids):
            f = fees["by_institute"].get(c["id"], {"collected": 0, "pending": 0})
            rows.append({"id": c["id"], "institute": c["name"], "region": c["region"], "city": c.get("city"),
                         "seats": int(seats.get(c["id"], 0)), "enrolled": enrolled.get(c["id"], 0),
                         "collected": f["collected"], "pending": f["pending"]})
        regions = {}
        for r in rows:
            g = regions.setdefault(r["region"], {"region": r["region"], "institutes": 0, "seats": 0,
                                                 "enrolled": 0, "collected": 0, "pending": 0})
            g["institutes"] += 1
            for k in ("seats", "enrolled", "collected", "pending"):
                g[k] += r[k]
        by_course = []
        try:
            for g in self.odoo.read_group("op.student", dom, ["trade"], ["trade"]):
                by_course.append({"course": _m2o_name(g["trade"]) or "No trade",
                                  "trade_id": _m2o_id(g["trade"]), "enrolled": g["__count"]})
        except OdooError:
            pass
        if not any(seats.values()):
            notes.append("No sitting capacity recorded for batches in this period.")
        notes.append("Enrolled = students whose batch runs during the selected period.")
        return {"institutes": rows, "regions": list(regions.values()),
                "by_course": sorted(by_course, key=lambda r: -r["enrolled"]), "notes": notes}

    def staff(self, cids=None) -> dict:
        groups = self.odoo.read_group("hr.employee", self._cdom(cids), ["company_id"], ["company_id"])
        total = sum(g["__count"] for g in groups)
        ho = sum(g["__count"] for g in groups if _m2o_id(g["company_id"]) == self.ho)
        return {"total": total, "head_office": ho, "notes": []}

    def passouts(self, cids=None) -> dict:
        base = int(self.map.data.get("students", {}).get("passouts_baseline", 0) or 0)
        try:
            dom = [("overall_status", "=", "completed")]
            n = self.odoo.search_count("sms.graduation.record", dom)
        except OdooError:
            n = 0
        return {"total": base + n, "recorded_in_odoo": n, "baseline": base,
                "notes": ["Pass-outs = historical baseline (mapping.yaml) + graduations completed in Odoo."]}

    # -- fees -------------------------------------------------------------------------------
    def _fee_domain(self, q: Q) -> list:
        return [("move_type", "=", "out_invoice"), ("state", "=", "posted"), ("student_id", "!=", False),
                ("invoice_date", ">=", q.df.isoformat()), ("invoice_date", "<=", q.dt.isoformat())] \
            + self._cdom(q.cids, "student_id.institute_id")

    def _fee_groups(self, q: Q) -> dict:
        groups = self.odoo.read_group("account.move", self._fee_domain(q),
                                      ["amount_total:sum", "amount_residual:sum"], ["student_id"])
        per_student = {_m2o_id(g["student_id"]): (g["amount_total"] or 0, g["amount_residual"] or 0)
                       for g in groups}
        students = {}
        if per_student:
            for s in self.odoo.search_read("op.student", [("id", "in", list(per_student))],
                                           ["institute_id", "trade"], context={"active_test": False}):
                students[s["id"]] = s
        by_inst = defaultdict(lambda: {"collected": 0.0, "pending": 0.0})
        by_course = defaultdict(lambda: {"collected": 0.0, "pending": 0.0, "trade_id": None})
        for sid, (total, residual) in per_student.items():
            s = students.get(sid, {})
            inst = _m2o_id(s.get("institute_id")) or 0
            course = _m2o_name(s.get("trade")) or "No trade"
            by_course[course]["trade_id"] = _m2o_id(s.get("trade"))
            for bucket in (by_inst[inst], by_course[course]):
                bucket["collected"] += total - residual
                bucket["pending"] += residual
        return {"per_student": per_student, "by_institute": by_inst, "by_course": by_course}

    def fees(self, q: Q) -> dict:
        g = self._fee_groups(q)
        names = {c["id"]: c["name"] for c in self.institutes()}

        def rec(c, p):
            return c / (c + p) if c + p else None

        by_inst = sorted(({"name": names.get(k, "No institute"), "institute_id": k or None,
                           "collected": v["collected"], "pending": v["pending"],
                           "recovery": rec(v["collected"], v["pending"])}
                          for k, v in g["by_institute"].items()), key=lambda r: r["name"])
        by_course = sorted(({"name": k, "trade_id": v["trade_id"], "collected": v["collected"],
                             "pending": v["pending"], "recovery": rec(v["collected"], v["pending"])}
                            for k, v in g["by_course"].items()), key=lambda r: r["name"])
        slabs = [{"slab": label, "index": i, "students": 0, "amount": 0.0} for i, (_, _, label) in enumerate(SLABS)]
        for _, residual in g["per_student"].values():
            i = _slab_index(residual)
            if i is not None:
                slabs[i]["students"] += 1
                slabs[i]["amount"] += residual
        collected = sum(v["collected"] for v in g["by_institute"].values())
        pending = sum(v["pending"] for v in g["by_institute"].values())
        return {
            "by_institute": by_inst, "by_course": by_course, "slabs": slabs,
            "totals": {"collected": collected, "pending": pending, "recovery": rec(collected, pending),
                       "students_with_dues": sum(s["students"] for s in slabs),
                       "billed_students": len(g["per_student"])},
            "notes": ["Fees = posted student invoices dated in the period. "
                      "Pending = unpaid balance (amount_residual) of those invoices."],
        }

    # -- income ---------------------------------------------------------------------------
    def income(self, q: Q) -> dict:
        groups = self._lines(q, INCOME_TYPES, ["account_id", "company_id"])
        accounts = self._account_info(list({_m2o_id(g["account_id"]) for g in groups}))
        fallback = self._fallback("income_sources")
        table = {n: {"source": n, "institutes": 0.0, "head_office": 0.0}
                 for n in self.map.income_names + [fallback]}
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            bucket = self.map.income_bucket(acc["code"]) or fallback
            side = "head_office" if _m2o_id(g["company_id"]) == self.ho else "institutes"
            table[bucket][side] += -(g["balance"] or 0)
        rows = [r for r in table.values() if r["institutes"] or r["head_office"] or r["source"] != fallback]
        notes = []
        if table[fallback]["institutes"] or table[fallback]["head_office"]:
            notes.append(f"Some income accounts are not mapped yet and show as '{fallback}'. "
                         "Open the Data check page to assign them in config/mapping.yaml.")
        funds = self._funds(q, notes)
        return {"sources": rows, "total": sum(r["institutes"] + r["head_office"] for r in rows),
                "head_office_total": sum(r["head_office"] for r in rows), **funds, "notes": notes}

    def _donation_domain(self, q: Q) -> list:
        return [("state", "in", ["sale", "done"]), ("x_support_type", "!=", False),
                ("date_order", ">=", f"{q.df.isoformat()} 00:00:00"),
                ("date_order", "<=", f"{q.dt.isoformat()} 23:59:59")] + self._cdom(q.cids)

    def _donor_classes(self, q: Q) -> tuple[list[dict], dict[int, tuple[str, str]], int]:
        groups = self.odoo.read_group("sale.order", self._donation_domain(q), ["amount_total:sum"], ["partner_id"])
        pids = [_m2o_id(g["partner_id"]) for g in groups if g.get("partner_id")]
        partners = {p["id"]: p for p in self.odoo.search_read(
            "res.partner", [("id", "in", pids)], ["country_code", "is_company", "category_id"],
            context={"active_test": False})} if pids else {}
        tag_ids = sorted({t for p in partners.values() for t in p.get("category_id") or []})
        tags = {t["id"]: t["name"] for t in self.odoo.search_read(
            "res.partner.category", [("id", "in", tag_ids)], ["name"])} if tag_ids else {}
        home = self.map.data["donors"].get("home_country_code", "PK")
        cls, untagged = {}, 0
        for pid, p in partners.items():
            names = [tags[t] for t in p.get("category_id") or [] if t in tags]
            untagged += not names
            scope = "international" if p.get("country_code") and p["country_code"] != home else "national"
            cls[pid] = (self.map.donor_category(names, bool(p.get("is_company"))), scope)
        return groups, cls, untagged

    def _funds(self, q: Q, notes: list) -> dict:
        try:
            groups, cls, untagged = self._donor_classes(q)
            types = self.odoo.read_group("sale.order", self._donation_domain(q), ["amount_total:sum"],
                                         ["x_support_type"])
        except OdooError as e:
            notes.append(f"Funds raised unavailable: {e}")
            return {"funds": [], "funds_national": 0, "funds_international": 0, "support_types": [],
                    "top_donors": []}
        cats: dict[tuple[str, str], dict] = {}
        for g in groups:
            c = cls.get(_m2o_id(g.get("partner_id")), (self.map.donor_category([], False), "national"))
            e = cats.setdefault(c, {"amount": 0.0, "donors": 0})
            e["amount"] += g["amount_total"] or 0
            e["donors"] += 1
        funds = [{"category": c, "scope": s, **v} for (c, s), v in sorted(cats.items())]
        top = sorted(({"donor": _m2o_name(g["partner_id"]) or "Unknown", "partner_id": _m2o_id(g["partner_id"]),
                       "gifts": g["__count"], "amount": g["amount_total"] or 0} for g in groups),
                     key=lambda r: -r["amount"])[:15]
        if untagged:
            notes.append(f"{untagged} donors have no category tag; they are classed as corporate or individual "
                         "by partner type. Donors with no country count as national.")
        return {"funds": funds,
                "funds_national": sum(f["amount"] for f in funds if f["scope"] == "national"),
                "funds_international": sum(f["amount"] for f in funds if f["scope"] == "international"),
                "support_types": [{"type": g["x_support_type"], "gifts": g["__count"],
                                   "amount": g["amount_total"] or 0} for g in types],
                "top_donors": top, "donor_count": len(groups)}

    # -- monthly / institutes ---------------------------------------------------------------
    def _monthly(self, df: date, dt: date, cids=None) -> list[dict]:
        q = Q(df, dt, cids)
        inc = self._lines(q, INCOME_TYPES, ["date:month"])
        exp = self._lines(q, EXPENSE_TYPES, ["date:month"])
        months = {m: {"month": m, "income": 0.0, "expenses": 0.0} for m in _months_between(df, dt)}
        for rows, key, sign in ((inc, "income", -1), (exp, "expenses", 1)):
            for g in rows:
                m = _month_key(g)
                months.setdefault(m, {"month": m, "income": 0.0, "expenses": 0.0})[key] += sign * (g["balance"] or 0)
        return [months[k] for k in sorted(months)]

    def monthly(self, q: Q) -> dict:
        return {"months": self._monthly(q.df, q.dt, q.cids), "notes": []}

    def institute_net(self, q: Q) -> dict:
        inc = self._lines(q, INCOME_TYPES, ["company_id"])
        exp = self._lines(q, EXPENSE_TYPES, ["company_id"])
        i = {_m2o_id(g["company_id"]): -(g["balance"] or 0) for g in inc}
        e = {_m2o_id(g["company_id"]): g["balance"] or 0 for g in exp}
        rows = [{"id": c["id"], "institute": c["name"], "region": c["region"],
                 "income": i.get(c["id"], 0.0), "expenses": e.get(c["id"], 0.0)} for c in self.institutes(q.cids)]
        ho = None
        if not q.cids or self.ho in q.cids:
            ho = {"id": self.ho, "institute": self._company_name(self.ho),
                  "income": i.get(self.ho, 0.0), "expenses": e.get(self.ho, 0.0)}
        return {"institutes": rows, "head_office": ho,
                "notes": ["Head Office income and costs are not allocated to institutes."]}

    def trend(self, company_id: int, dt: date) -> dict:
        start = (dt.replace(day=1) - timedelta(days=330)).replace(day=1)
        return {"institute": self._company_name(company_id),
                "months": self._monthly(start, dt, (company_id,)), "notes": []}

    # -- expenses / purchases ---------------------------------------------------------------
    def expenses(self, q: Q) -> dict:
        groups = self._lines(q, EXPENSE_TYPES, ["account_id"])
        accounts = self._account_info([_m2o_id(g["account_id"]) for g in groups])
        fallback = self._fallback("expense_categories")
        table = {n: 0.0 for n in self.map.expense_names + [fallback]}
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            table[self.map.expense_bucket(acc["code"]) or fallback] += g["balance"] or 0
        salary = self.map.salary_categories
        rows = [{"category": k, "amount": v, "salary": k in salary} for k, v in table.items() if v]
        total = sum(table.values())
        enrolled = sum(r["enrolled"] for r in self.strength(q)["institutes"])
        notes = []
        if table[fallback]:
            notes.append(f"Some expense accounts are not mapped yet and show as '{fallback}'.")
        return {"categories": rows, "total": total, "salaries": sum(r["amount"] for r in rows if r["salary"]),
                "cost_per_student_month": total / enrolled / q.months if enrolled else None, "notes": notes}

    def _po_domain(self, q: Q) -> list:
        return [("state", "in", ["purchase", "done"]),
                ("date_approve", ">=", f"{q.df.isoformat()} 00:00:00"),
                ("date_approve", "<=", f"{q.dt.isoformat()} 23:59:59")] + self._cdom(q.cids)

    def purchases(self, q: Q) -> dict:
        groups = self.odoo.read_group("purchase.order", self._po_domain(q), ["amount_total:sum"], ["partner_id"])
        rows = sorted(({"vendor": _m2o_name(g["partner_id"]) or "Unknown", "partner_id": _m2o_id(g["partner_id"]),
                        "orders": g["__count"], "amount": g["amount_total"] or 0} for g in groups),
                      key=lambda r: -r["amount"])
        total = sum(r["amount"] for r in rows)
        top5 = sum(r["amount"] for r in rows[:5])
        return {"vendors": rows[:15], "total": total, "vendor_count": len(rows),
                "orders": sum(r["orders"] for r in rows), "top5_share": top5 / total if total else None,
                "notes": ["Confirmed purchase orders (state Purchase Order or Locked), by approval date."]}

    # -- accounting ----------------------------------------------------------------------
    def pnl(self, q: Q) -> dict:
        prev = q.previous()
        cur_g = self._lines(q, INCOME_TYPES + EXPENSE_TYPES, ["account_id"])
        prev_g = self._lines(prev, INCOME_TYPES + EXPENSE_TYPES, ["account_id"])
        cur = {_m2o_id(g["account_id"]): g["balance"] or 0 for g in cur_g}
        old = {_m2o_id(g["account_id"]): g["balance"] or 0 for g in prev_g}
        accounts = self._account_info(list(set(cur) | set(old)))
        sections = []
        for name, types, sign in PNL_SECTIONS:
            rows = []
            for aid, acc in accounts.items():
                if acc["account_type"] in types:
                    rows.append({"account_id": aid, "code": acc["code"], "name": acc["name"],
                                 "current": sign * cur.get(aid, 0), "previous": sign * old.get(aid, 0)})
            rows.sort(key=lambda r: -abs(r["current"]))
            sections.append({"section": name, "sign": sign, "accounts": rows,
                             "current": sum(r["current"] for r in rows), "previous": sum(r["previous"] for r in rows)})
        inc = sections[0]
        exp_cur = sum(s["current"] for s in sections[1:])
        exp_prev = sum(s["previous"] for s in sections[1:])
        return {"sections": sections, "period": q.as_dict(), "previous_period": prev.as_dict(),
                "net": {"current": inc["current"] - exp_cur, "previous": inc["previous"] - exp_prev},
                "notes": ["Posted entries only. Previous = the same-length period just before."]}

    def _bs_groups(self, as_of: date, cids) -> tuple[list[dict], dict[int, dict]]:
        groups = self._lines(None, ASSET_TYPES + LIAB_TYPES + EQUITY_TYPES, ["account_id"], dt=as_of, cids=cids)
        return groups, self._account_info([_m2o_id(g["account_id"]) for g in groups])

    def _bs_line_for(self, acc: dict) -> tuple[str, str, int] | None:
        bs = self.map.data["balance_sheet"]
        for pass_ in ("prefixes", "account_types"):
            for side, sign in (("liabilities", -1), ("assets", 1)):
                cand = [x for x in bs[side] if x.get(pass_)]
                b = Mapping._match(cand, acc["code"] if pass_ == "prefixes" else "",
                                   acc["account_type"] if pass_ == "account_types" else None)
                if b:
                    return side, b["name"], sign
        if acc["account_type"] in ASSET_TYPES:
            return "assets", "Other assets", 1
        if acc["account_type"] in LIAB_TYPES:
            return "liabilities", "Other liabilities", -1
        return None

    def balance(self, as_of: date, cids=None) -> dict:
        groups, accounts = self._bs_groups(as_of, cids)
        bs = self.map.data["balance_sheet"]
        lines = {"assets": {b["name"]: {"line": b["name"], "amount": 0.0, "accounts": []} for b in bs["assets"]},
                 "liabilities": {b["name"]: {"line": b["name"], "amount": 0.0, "accounts": []}
                                 for b in bs["liabilities"]}}
        equity = 0.0
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            bal = g["balance"] or 0
            hit = self._bs_line_for(acc)
            if not hit:
                equity += -bal
                continue
            side, name, sign = hit
            entry = lines[side].setdefault(name, {"line": name, "amount": 0.0, "accounts": []})
            entry["amount"] += sign * bal
            entry["accounts"].append({"account_id": acc["id"], "code": acc["code"], "name": acc["name"],
                                      "amount": sign * bal})
        free = sum(lines["assets"][b["name"]]["amount"] for b in bs["assets"] if b.get("free_cash"))
        restricted = sum(lines["liabilities"][b["name"]]["amount"] for b in bs["liabilities"] if b.get("restricted"))
        last3 = self._monthly((as_of.replace(day=1) - timedelta(days=62)).replace(day=1), as_of, cids)
        avg_exp = sum(m["expenses"] for m in last3) / max(1, len(last3))
        assets = [v for v in lines["assets"].values() if v["amount"]]
        liabs = [v for v in lines["liabilities"].values() if v["amount"]]
        for v in assets + liabs:
            v["accounts"].sort(key=lambda a: -abs(a["amount"]))
        ta, tl = sum(v["amount"] for v in assets), sum(v["amount"] for v in liabs)
        return {"as_of": as_of.isoformat(), "assets": assets, "liabilities": liabs,
                "total_assets": ta, "total_liabilities": tl, "net_assets": ta - tl, "equity_booked": equity,
                "free_cash": free - restricted, "monthly_burn": avg_exp,
                "runway_months": (free - restricted) / avg_exp if avg_exp else None,
                "notes": ["Lines without account prefixes in mapping.yaml fall back to Odoo account types. "
                          "Net assets include the current year's unclosed surplus."]}

    def cash(self, q: Q) -> dict:
        opening = self._lines(None, ["asset_cash"], ["account_id"], dt=q.df - timedelta(days=1), cids=q.cids)
        moves = self._lines(q, ["asset_cash"], ["account_id"], fields=["debit:sum", "credit:sum", "balance:sum"])
        monthly = self._lines(q, ["asset_cash"], ["date:month"], fields=["debit:sum", "credit:sum"])
        ids = list({_m2o_id(g["account_id"]) for g in opening + moves})
        accounts = self._account_info(ids)
        op = {_m2o_id(g["account_id"]): g["balance"] or 0 for g in opening}
        mv = {_m2o_id(g["account_id"]): g for g in moves}
        rows = []
        for aid in ids:
            g = mv.get(aid, {})
            closing = op.get(aid, 0) + (g.get("balance") or 0)
            rows.append({"account_id": aid, "code": accounts[aid]["code"], "name": accounts[aid]["name"],
                         "opening": op.get(aid, 0), "inflow": g.get("debit") or 0, "outflow": g.get("credit") or 0,
                         "closing": closing})
        rows.sort(key=lambda r: -r["closing"])
        months = {m: {"month": m, "inflow": 0.0, "outflow": 0.0} for m in _months_between(q.df, q.dt)}
        for g in monthly:
            m = months.setdefault(_month_key(g), {"month": _month_key(g), "inflow": 0.0, "outflow": 0.0})
            m["inflow"] += g.get("debit") or 0
            m["outflow"] += g.get("credit") or 0
        return {"accounts": rows, "months": [months[k] for k in sorted(months)],
                "opening": sum(r["opening"] for r in rows), "closing": sum(r["closing"] for r in rows),
                "inflow": sum(r["inflow"] for r in rows), "outflow": sum(r["outflow"] for r in rows),
                "notes": ["Bank and cash accounts (account type Bank and Cash). Internal transfers count both ways."]}

    def _open_items_domain(self, kind: str, as_of: date, cids) -> list:
        t = "asset_receivable" if kind == "receivable" else "liability_payable"
        return [("parent_state", "=", "posted"), ("account_id.account_type", "=", t),
                ("reconciled", "=", False), ("amount_residual", "!=", 0),
                ("date", "<=", as_of.isoformat())] + self._cdom(cids)

    def _open_items(self, kind: str, as_of: date, cids) -> list[dict]:
        return self.odoo.search_read("account.move.line", self._open_items_domain(kind, as_of, cids),
                                     ["partner_id", "amount_residual", "date_maturity", "date", "move_id",
                                      "company_id", "name"], limit=20000)

    def aging(self, as_of: date, cids=None, kind: str = "receivable") -> dict:
        sign = 1 if kind == "receivable" else -1
        buckets = [{"bucket": label, "index": i, "amount": 0.0, "items": 0} for i, (_, _, label) in enumerate(AGING)]
        partners: dict = defaultdict(lambda: [0.0] * len(AGING))
        names = {}
        for line in self._open_items(kind, as_of, cids):
            due = line.get("date_maturity") or line.get("date")
            days = (as_of - date.fromisoformat(due)).days if due else 0
            i = _aging_index(days)
            amt = sign * (line.get("amount_residual") or 0)
            buckets[i]["amount"] += amt
            buckets[i]["items"] += 1
            pid = _m2o_id(line.get("partner_id")) or 0
            names[pid] = _m2o_name(line.get("partner_id")) or "No partner"
            partners[pid][i] += amt
        top = sorted(({"partner": names[p], "partner_id": p or None, "buckets": v, "total": sum(v)}
                      for p, v in partners.items()), key=lambda r: -r["total"])[:20]
        return {"kind": kind, "as_of": as_of.isoformat(), "buckets": buckets, "partners": top,
                "total": sum(b["amount"] for b in buckets),
                "overdue": sum(b["amount"] for b in buckets[1:]),
                "notes": ["Open (unreconciled) posted items. Ages are counted from the due date "
                          "(or the entry date when there is no due date). Residuals are as of today."]}

    def budget(self, q: Q) -> dict:
        try:
            rows = self.odoo.search_read(
                "crossovered.budget.lines",
                [("date_from", "<=", q.dt.isoformat()), ("date_to", ">=", q.df.isoformat()),
                 ("crossovered_budget_id.state", "not in", ["cancel", "draft"])] + self._cdom(q.cids),
                ["crossovered_budget_id", "general_budget_id", "analytic_account_id", "date_from", "date_to",
                 "planned_amount", "practical_amount", "company_id"], limit=2000)
        except OdooError as e:
            return {"available": False, "lines": [], "notes": [f"Budgets unavailable: {e}"]}
        out = defaultdict(lambda: {"planned": 0.0, "actual": 0.0})
        for r in rows:
            key = _m2o_name(r.get("general_budget_id")) or _m2o_name(r.get("analytic_account_id")) or "Budget"
            out[key]["planned"] += r.get("planned_amount") or 0
            out[key]["actual"] += r.get("practical_amount") or 0
        lines = sorted(({"line": k, **v, "used": v["actual"] / v["planned"] if v["planned"] else None}
                        for k, v in out.items()), key=lambda r: -abs(r["planned"]))
        return {"available": bool(rows), "lines": lines,
                "planned": sum(l["planned"] for l in lines), "actual": sum(l["actual"] for l in lines),
                "notes": [] if rows else ["No confirmed budgets overlap this period."]}

    def approvals(self, cids=None) -> dict:
        items = []

        def add(model, label_map, groups, kind_label, amount_field="amount_total"):
            for g in groups:
                st = g.get("state")
                items.append({"model": model, "state": st, "label": f"{kind_label}: {label_map.get(st, st)}",
                              "count": g["__count"], "amount": g.get(amount_field) or 0})

        try:
            gs = self.odoo.read_group("account.move", [("state", "in", list(MOVE_WAITING))] + self._cdom(cids),
                                      ["amount_total:sum"], ["state", "move_type"])
            for g in gs:
                items.append({"model": "account.move", "state": g["state"], "move_type": g.get("move_type"),
                              "label": f"{MOVE_TYPES.get(g.get('move_type'), 'Entries')}: "
                                       f"{MOVE_WAITING.get(g['state'], g['state'])}",
                              "count": g["__count"], "amount": g.get("amount_total") or 0})
        except OdooError:
            pass
        for model, states, label in (("purchase.order", PO_WAITING, "Purchase orders"),
                                     ("purchase.request", PR_WAITING, "Purchase requests")):
            try:
                fields = ["amount_total:sum"] if model == "purchase.order" else []
                add(model, states, self.odoo.read_group(model, [("state", "in", list(states))] + self._cdom(cids),
                                                        fields, ["state"]), label)
            except OdooError:
                pass
        items.sort(key=lambda r: -r["count"])
        return {"items": items, "total": sum(i["count"] for i in items),
                "notes": ["Records sitting in an approval state right now (not limited to the period)."]}

    # -- mapping helper ------------------------------------------------------------------
    def unmapped(self, q: Q) -> dict:
        out = {}
        for key, types, fn in (("income", INCOME_TYPES, self.map.income_bucket),
                               ("expenses", EXPENSE_TYPES, self.map.expense_bucket)):
            groups = self._lines(q, types, ["account_id"])
            accounts = self._account_info([_m2o_id(g["account_id"]) for g in groups])
            out[key] = sorted(
                ({"account_id": _m2o_id(g["account_id"]), "code": accounts[_m2o_id(g["account_id"])]["code"],
                  "name": accounts[_m2o_id(g["account_id"])]["name"], "amount": abs(g["balance"] or 0)}
                 for g in groups if not fn(accounts[_m2o_id(g["account_id"])]["code"])),
                key=lambda r: -r["amount"])
        out["notes"] = []
        return out

    # -- drill-down --------------------------------------------------------------------------
    def _bucket_account_ids(self, p: dict, q: Q) -> tuple[list[int], date | None, date]:
        """Resolve a dashboard bucket to account ids and the date window to use."""
        bt, name = p.get("bucket_type"), p.get("bucket")
        if bt in ("income", "expense", "pnl"):
            types = INCOME_TYPES if bt == "income" else EXPENSE_TYPES
            if bt == "pnl":
                types = next((t for s, t, _ in PNL_SECTIONS if s == name), INCOME_TYPES + EXPENSE_TYPES)
            groups = self._lines(q, types, ["account_id"])
            ids = [_m2o_id(g["account_id"]) for g in groups]
            if bt == "pnl":
                return ids, q.df, q.dt
            acc = self._account_info(ids)
            fn = self.map.income_bucket if bt == "income" else self.map.expense_bucket
            fb = self._fallback("income_sources" if bt == "income" else "expense_categories")
            return [i for i in ids if (fn(acc[i]["code"]) or fb) == name], q.df, q.dt
        if bt in ("assets", "liabilities"):
            groups, acc = self._bs_groups(q.dt, q.cids)
            ids = [_m2o_id(g["account_id"]) for g in groups]
            return [i for i in ids if (self._bs_line_for(acc[i]) or (None, None))[1] == name], None, q.dt
        if bt == "cash":
            groups = self._lines(q, ["asset_cash"], ["account_id"])
            return [_m2o_id(g["account_id"]) for g in groups], q.df, q.dt
        return [], q.df, q.dt

    def _page(self, model: str, domain: list, fields: list[str], offset: int, limit: int, order: str,
              sum_field: str | None) -> tuple[list[dict], int, float | None]:
        fields = self._has_fields(model, fields)
        rows = self.odoo.search_read(model, domain, fields, offset=offset, limit=limit, order=order)
        total = self.odoo.search_count(model, domain)
        s = None
        if sum_field:
            g = self.odoo.read_group(model, domain, [f"{sum_field}:sum"], [])
            s = (g[0].get(sum_field) if g else 0) or 0
        return rows, total, s

    def drill(self, kind: str, p: dict, q: Q, offset: int = 0, limit: int = 50, search: str = "") -> dict:
        fn = getattr(self, f"_drill_{kind}", None)
        if not fn:
            raise ValueError(f"Unknown drill kind: {kind}")
        out = fn(p, q, offset, limit, (search or "").strip())
        out["kind"] = kind
        return out

    def _drill_accounts(self, p, q, offset, limit, search):
        ids, df, dt = self._bucket_account_ids(p, q)
        if not ids:
            return {"title": p.get("bucket", "Accounts"), "rows": [], "total_count": 0, "sum": 0, "columns": []}
        groups = self.odoo.read_group("account.move.line",
                                      self._line_domain(df, dt, q.cids, None, [("account_id", "in", ids)]),
                                      ["balance:sum", "debit:sum", "credit:sum"], ["account_id"])
        acc = self._account_info([_m2o_id(g["account_id"]) for g in groups])
        sign = -1 if p.get("bucket_type") in ("income", "liabilities") or p.get("bucket") == "Income" else 1
        rows = []
        for g in groups:
            a = acc[_m2o_id(g["account_id"])]
            if search and search.lower() not in f"{a['code']} {a['name']}".lower():
                continue
            rows.append({"_id": a["id"], "_model": "account.account", "_link": self._link("account.account", a["id"]),
                         "_drill": {"kind": "lines", "params": {"account_id": a["id"],
                                                                "scope": "period" if df else "as_of"}},
                         "code": a["code"], "account": a["name"], "entries": g["__count"],
                         "amount": sign * (g["balance"] or 0)})
        rows.sort(key=lambda r: -abs(r["amount"]))
        return {"title": p.get("bucket", "Accounts"), "rows": rows[offset:offset + limit],
                "total_count": len(rows), "sum": sum(r["amount"] for r in rows),
                "columns": [{"key": "code", "label": "Code"}, {"key": "account", "label": "Account"},
                            {"key": "entries", "label": "Entries", "type": "int"},
                            {"key": "amount", "label": "Amount", "type": "money"}]}

    def _drill_lines(self, p, q, offset, limit, search):
        extra = []
        title = "Journal items"
        if p.get("account_id"):
            extra.append(("account_id", "=", int(p["account_id"])))
            a = self._account_info([int(p["account_id"])])[int(p["account_id"])]
            title = f"{a['code']} {a['name']}"
        elif p.get("bucket_type"):
            ids, _, _ = self._bucket_account_ids(p, q)
            extra.append(("account_id", "in", ids))
            title = p.get("bucket", title)
        if p.get("types"):
            extra.append(("account_id.account_type", "in", p["types"].split(",")))
        if p.get("partner_id"):
            extra.append(("partner_id", "=", int(p["partner_id"])))
        df, dt = (None, q.dt) if p.get("scope") == "as_of" else (q.df, q.dt)
        if p.get("month"):
            df, dt = _month_range(p["month"])
            title += f" · {p['month']}"
        cids = (int(p["company_id"]),) if p.get("company_id") else q.cids
        if search:
            extra += ["|", "|", ("name", "ilike", search), ("move_id.name", "ilike", search),
                      ("partner_id.name", "ilike", search)]
        dom = self._line_domain(df, dt, cids, None, extra)
        rows, total, s = self._page("account.move.line", dom,
                                    ["date", "move_id", "account_id", "partner_id", "name", "company_id",
                                     "debit", "credit", "balance"], offset, limit, "date desc, id desc", "balance")
        out = [{"_id": r["id"], "_model": "account.move", "_link": self._link("account.move", _m2o_id(r["move_id"])),
                "date": r["date"], "entry": _m2o_name(r["move_id"]), "account": _m2o_name(r["account_id"]),
                "partner": _m2o_name(r.get("partner_id")), "label": r.get("name"),
                "company": _m2o_name(r.get("company_id")), "debit": r["debit"], "credit": r["credit"],
                "balance": r["balance"]} for r in rows]
        return {"title": title, "rows": out, "total_count": total, "sum": s,
                "columns": [{"key": "date", "label": "Date", "type": "date"}, {"key": "entry", "label": "Entry"},
                            {"key": "account", "label": "Account"}, {"key": "partner", "label": "Partner"},
                            {"key": "label", "label": "Label"}, {"key": "company", "label": "Institute"},
                            {"key": "debit", "label": "Debit", "type": "money"},
                            {"key": "credit", "label": "Credit", "type": "money"},
                            {"key": "balance", "label": "Balance", "type": "money"}]}

    def _drill_students(self, p, q, offset, limit, search):
        dom = self._batch_overlap(q) + self._cdom(q.cids, "institute_id")
        title = "Students"
        if p.get("institute_id"):
            dom.append(("institute_id", "=", int(p["institute_id"])))
            title = f"Students · {self._company_name(int(p['institute_id']))}"
        if p.get("trade_id"):
            dom.append(("trade", "=", int(p["trade_id"])))
            title = f"Students · {p.get('course', 'course')}"
        if p.get("region"):
            ids = [c["id"] for c in self.institutes() if c["region"] == p["region"]]
            dom.append(("institute_id", "in", ids))
            title = f"Students · {p['region']}"
        if p.get("slab") not in (None, ""):
            idx = int(p["slab"])
            g = self._fee_groups(q)
            sids = [sid for sid, (_, res) in g["per_student"].items() if _slab_index(res) == idx]
            dom = [("id", "in", sids)]
            title = f"Students with dues {SLABS[idx][2]}"
        if search:
            dom.append(("name", "ilike", search))
        rows, total, _ = self._page("op.student", dom, ["name", "gr_no", "institute_id", "batch_id", "trade",
                                                         "shift", "mobile"], offset, limit, "name", None)
        out = [{"_id": r["id"], "_model": "op.student", "_link": self._link("op.student", r["id"]),
                "_drill": {"kind": "invoices", "params": {"student_id": r["id"], "student": r["name"]}},
                "name": r["name"], "gr_no": r.get("gr_no") or "", "institute": _m2o_name(r.get("institute_id")),
                "batch": _m2o_name(r.get("batch_id")), "course": _m2o_name(r.get("trade")),
                "shift": r.get("shift") if isinstance(r.get("shift"), str) else _m2o_name(r.get("shift"))}
               for r in rows]
        return {"title": title, "rows": out, "total_count": total, "sum": None,
                "columns": [{"key": "name", "label": "Student"}, {"key": "gr_no", "label": "GR no."},
                            {"key": "institute", "label": "Institute"}, {"key": "batch", "label": "Batch"},
                            {"key": "course", "label": "Course"}, {"key": "shift", "label": "Shift"}]}

    def _drill_invoices(self, p, q, offset, limit, search):
        dom = self._fee_domain(q)
        title = "Student invoices"
        if p.get("student_id"):
            dom = [("move_type", "=", "out_invoice"), ("state", "=", "posted"),
                   ("student_id", "=", int(p["student_id"]))]
            title = f"Invoices · {p.get('student', 'student')}"
        if p.get("institute_id"):
            dom.append(("student_id.institute_id", "=", int(p["institute_id"])))
            title = f"Fee invoices · {self._company_name(int(p['institute_id']))}"
        if p.get("trade_id"):
            dom.append(("student_id.trade", "=", int(p["trade_id"])))
            title = f"Fee invoices · {p.get('course', 'course')}"
        if p.get("pending") in ("1", "true", True):
            dom.append(("amount_residual", ">", 0))
            title += " (unpaid)"
        if search:
            dom += ["|", ("name", "ilike", search), ("partner_id.name", "ilike", search)]
        rows, total, s = self._page("account.move", dom,
                                    ["name", "invoice_date", "invoice_date_due", "student_id", "partner_id",
                                     "company_id", "amount_total", "amount_residual", "payment_state"],
                                    offset, limit, "invoice_date desc, id desc", "amount_residual")
        out = [{"_id": r["id"], "_model": "account.move", "_link": self._link("account.move", r["id"]),
                "number": r["name"], "date": r.get("invoice_date"), "due": r.get("invoice_date_due"),
                "student": _m2o_name(r.get("student_id")) or _m2o_name(r.get("partner_id")),
                "company": _m2o_name(r.get("company_id")), "total": r.get("amount_total"),
                "pending": r.get("amount_residual"), "status": r.get("payment_state")} for r in rows]
        return {"title": title, "rows": out, "total_count": total, "sum": s, "sum_label": "Pending",
                "columns": [{"key": "number", "label": "Invoice"}, {"key": "date", "label": "Date", "type": "date"},
                            {"key": "due", "label": "Due", "type": "date"}, {"key": "student", "label": "Student"},
                            {"key": "company", "label": "Company"},
                            {"key": "total", "label": "Total", "type": "money"},
                            {"key": "pending", "label": "Pending", "type": "money"},
                            {"key": "status", "label": "Status", "type": "status"}]}

    def _drill_donations(self, p, q, offset, limit, search):
        dom = self._donation_domain(q)
        title = "Donations"
        if p.get("partner_id"):
            dom.append(("partner_id", "=", int(p["partner_id"])))
            title = f"Donations · {p.get('donor', 'donor')}"
        if p.get("support_type"):
            dom.append(("x_support_type", "=", p["support_type"]))
            title = f"Donations · {p['support_type']}"
        if p.get("category"):
            _, cls, _ = self._donor_classes(q)
            pids = [pid for pid, (c, s) in cls.items()
                    if c == p["category"] and (not p.get("scope") or s == p["scope"])]
            dom.append(("partner_id", "in", pids))
            title = f"Donations · {p['category']}"
        if search:
            dom += ["|", "|", ("name", "ilike", search), ("partner_id.name", "ilike", search),
                    ("x_reference_number", "ilike", search)]
        rows, total, s = self._page("sale.order", dom, ["name", "date_order", "partner_id", "x_support_type",
                                                         "x_reference_number", "company_id", "amount_total"],
                                    offset, limit, "date_order desc, id desc", "amount_total")
        out = [{"_id": r["id"], "_model": "sale.order", "_link": self._link("sale.order", r["id"]),
                "_drill": {"kind": "donations", "params": {"partner_id": _m2o_id(r.get("partner_id")),
                                                           "donor": _m2o_name(r.get("partner_id"))}}
                if not p.get("partner_id") else None,
                "order": r["name"], "date": (r.get("date_order") or "")[:10], "donor": _m2o_name(r.get("partner_id")),
                "type": r.get("x_support_type"), "receipt": r.get("x_reference_number") or "",
                "company": _m2o_name(r.get("company_id")), "amount": r.get("amount_total")} for r in rows]
        return {"title": title, "rows": out, "total_count": total, "sum": s,
                "columns": [{"key": "order", "label": "Order"}, {"key": "date", "label": "Date", "type": "date"},
                            {"key": "donor", "label": "Donor"}, {"key": "type", "label": "Type", "type": "status"},
                            {"key": "receipt", "label": "Receipt"}, {"key": "company", "label": "Company"},
                            {"key": "amount", "label": "Amount", "type": "money"}]}

    def _drill_orders(self, p, q, offset, limit, search):
        dom = self._po_domain(q)
        title = "Purchase orders"
        if p.get("partner_id"):
            dom.append(("partner_id", "=", int(p["partner_id"])))
            title = f"Purchase orders · {p.get('vendor', 'vendor')}"
        if search:
            dom += ["|", ("name", "ilike", search), ("partner_id.name", "ilike", search)]
        rows, total, s = self._page("purchase.order", dom, ["name", "date_approve", "partner_id", "company_id",
                                                             "amount_total", "invoice_status", "state"],
                                    offset, limit, "date_approve desc, id desc", "amount_total")
        out = [{"_id": r["id"], "_model": "purchase.order", "_link": self._link("purchase.order", r["id"]),
                "order": r["name"], "date": (r.get("date_approve") or "")[:10], "vendor": _m2o_name(r.get("partner_id")),
                "company": _m2o_name(r.get("company_id")), "billing": r.get("invoice_status"),
                "amount": r.get("amount_total")} for r in rows]
        return {"title": title, "rows": out, "total_count": total, "sum": s,
                "columns": [{"key": "order", "label": "PO"}, {"key": "date", "label": "Approved", "type": "date"},
                            {"key": "vendor", "label": "Vendor"}, {"key": "company", "label": "Company"},
                            {"key": "billing", "label": "Billing", "type": "status"},
                            {"key": "amount", "label": "Amount", "type": "money"}]}

    def _drill_approvals(self, p, q, offset, limit, search):
        model, state = p.get("model"), p.get("state")
        allowed = {"account.move": MOVE_WAITING, "purchase.order": PO_WAITING, "purchase.request": PR_WAITING}
        if model not in allowed or state not in allowed[model]:
            raise ValueError("Unknown approval queue")
        dom = [("state", "=", state)] + self._cdom(q.cids)
        if p.get("move_type"):
            dom.append(("move_type", "=", p["move_type"]))
        if search:
            dom.append(("name", "ilike", search))
        date_f = {"account.move": "date", "purchase.order": "date_order", "purchase.request": "date_start"}[model]
        amt = "amount_total" if model != "purchase.request" else None
        fields = ["name", date_f, "partner_id", "company_id", "create_uid", "write_date"] + ([amt] if amt else [])
        rows, total, s = self._page(model, dom, fields, offset, limit, "write_date asc", amt)
        today = date.today()
        out = []
        for r in rows:
            wd = (r.get("write_date") or "")[:10]
            out.append({"_id": r["id"], "_model": model, "_link": self._link(model, r["id"]),
                        "ref": r.get("name"), "date": (r.get(date_f) or "")[:10] if r.get(date_f) else "",
                        "partner": _m2o_name(r.get("partner_id")), "company": _m2o_name(r.get("company_id")),
                        "by": _m2o_name(r.get("create_uid")),
                        "waiting_days": (today - date.fromisoformat(wd)).days if wd else None,
                        "amount": r.get(amt) if amt else None})
        return {"title": f"{allowed[model][state]}", "rows": out, "total_count": total, "sum": s,
                "columns": [{"key": "ref", "label": "Reference"}, {"key": "date", "label": "Date", "type": "date"},
                            {"key": "partner", "label": "Partner"}, {"key": "company", "label": "Company"},
                            {"key": "by", "label": "Created by"},
                            {"key": "waiting_days", "label": "Days since change", "type": "int"},
                            {"key": "amount", "label": "Amount", "type": "money"}]}

    def _drill_open_items(self, p, q, offset, limit, search):
        kind = p.get("aging_kind", "receivable")
        sign = 1 if kind == "receivable" else -1
        lines = self._open_items(kind, q.dt, q.cids)
        out = []
        for l in lines:
            due = l.get("date_maturity") or l.get("date")
            days = (q.dt - date.fromisoformat(due)).days if due else 0
            if p.get("bucket") not in (None, "") and _aging_index(days) != int(p["bucket"]):
                continue
            if p.get("partner_id") and _m2o_id(l.get("partner_id")) != int(p["partner_id"]):
                continue
            row = {"_id": l["id"], "_model": "account.move", "_link": self._link("account.move", _m2o_id(l["move_id"])),
                   "entry": _m2o_name(l["move_id"]), "partner": _m2o_name(l.get("partner_id")) or "",
                   "company": _m2o_name(l.get("company_id")), "due": due, "days": max(days, 0),
                   "amount": sign * (l.get("amount_residual") or 0)}
            if search and search.lower() not in f"{row['entry']} {row['partner']}".lower():
                continue
            out.append(row)
        out.sort(key=lambda r: -r["days"])
        label = "Receivables" if kind == "receivable" else "Payables"
        if p.get("bucket") not in (None, ""):
            label += f" · {AGING[int(p['bucket'])][2]}"
        return {"title": label, "rows": out[offset:offset + limit], "total_count": len(out),
                "sum": sum(r["amount"] for r in out),
                "columns": [{"key": "entry", "label": "Entry"}, {"key": "partner", "label": "Partner"},
                            {"key": "company", "label": "Company"}, {"key": "due", "label": "Due", "type": "date"},
                            {"key": "days", "label": "Days overdue", "type": "int"},
                            {"key": "amount", "label": "Open amount", "type": "money"}]}
