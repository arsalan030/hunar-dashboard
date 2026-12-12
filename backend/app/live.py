"""Live provider: computes every dashboard figure from Odoo with read-only calls.

Model and field names come from the THF Odoo 17 custom modules
(lcl_sms, sms_ext, hammad_customization, account_approval_hunar, ...).
Only posted journal entries and confirmed orders are counted.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .mapping import Mapping
from .odoo_client import OdooError, OdooReadOnlyClient

INCOME_TYPES = ["income", "income_other"]
EXPENSE_TYPES = ["expense", "expense_depreciation", "expense_direct_cost"]
SLABS = [(0, 10_000, "0 – 10,000"), (10_000, 20_000, "10,001 – 20,000"),
         (20_000, 30_000, "20,001 – 30,000"), (30_000, 40_000, "30,001 – 40,000"),
         (40_000, 50_000, "40,001 – 50,000"), (50_000, float("inf"), "Above 50,000")]


def _m2o_id(v):
    return v[0] if isinstance(v, (list, tuple)) and v else (v or None)


def _m2o_name(v):
    return v[1] if isinstance(v, (list, tuple)) and len(v) > 1 else None


def _month_key(group: dict, field: str = "date") -> str:
    rng = (group.get("__range") or {}).get(f"{field}:month")
    if rng and rng.get("from"):
        return rng["from"][:7]
    # fallback: label like "July 2026"
    from datetime import datetime
    return datetime.strptime(group[f"{field}:month"], "%B %Y").strftime("%Y-%m")


def _months_between(df: date, dt: date) -> list[str]:
    out, cur = [], df.replace(day=1)
    while cur <= dt:
        out.append(cur.strftime("%Y-%m"))
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


class LiveProvider:
    mode = "live"

    def __init__(self, client: OdooReadOnlyClient, mapping: Mapping, head_office_id: int):
        self.odoo = client
        self.map = mapping
        self.ho = head_office_id
        self._companies: list[dict] | None = None
        self._accounts: dict[int, dict] = {}

    # -- helpers ------------------------------------------------------------------------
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

    def institutes(self) -> list[dict]:
        return [c for c in self.companies() if c["id"] != self.ho]

    def _account_info(self, ids: list[int]) -> dict[int, dict]:
        missing = [i for i in ids if i not in self._accounts]
        if missing:
            for a in self.odoo.search_read("account.account", [("id", "in", missing)],
                                           ["code", "name", "account_type"],
                                           context={"active_test": False}):
                self._accounts[a["id"]] = a
        return {i: self._accounts.get(i, {"code": "", "name": "?", "account_type": ""}) for i in ids}

    def _lines(self, df: date | None, dt: date, account_types: list[str], groupby: list[str],
               extra: list | None = None) -> list[dict]:
        domain = [("parent_state", "=", "posted"), ("date", "<=", dt.isoformat()),
                  ("account_id.account_type", "in", account_types)]
        if df:
            domain.append(("date", ">=", df.isoformat()))
        domain += extra or []
        return self.odoo.read_group("account.move.line", domain, ["balance:sum"], groupby)

    # -- meta -------------------------------------------------------------------------------
    def meta(self) -> dict:
        today = date.today()
        fy_start = date(today.year if today.month >= 7 else today.year - 1, 7, 1)
        return {
            "mode": self.mode,
            "default_period": {"date_from": fy_start.isoformat(), "date_to": today.isoformat()},
            "institutes": [{"id": c["id"], "name": c["name"], "region": c["region"]} for c in self.institutes()],
        }

    # -- students ---------------------------------------------------------------------------
    def strength(self, df: date, dt: date) -> dict:
        notes = []
        batch_overlap = [("batch_id.start_date", "<=", dt.isoformat()), ("batch_id.end_date", ">=", df.isoformat())]
        enrolled = defaultdict(int)
        for g in self.odoo.read_group("op.student", batch_overlap + [("institute_id", "!=", False)],
                                      ["institute_id"], ["institute_id"]):
            enrolled[_m2o_id(g["institute_id"])] = g["__count"]
        seats = defaultdict(float)
        try:
            cap_domain = [("batch.start_date", "<=", dt.isoformat()), ("batch.end_date", ">=", df.isoformat())]
            for g in self.odoo.read_group("sitting.capacity", cap_domain, ["sitting_capacity:sum"], ["institute"]):
                seats[_m2o_id(g["institute"])] = g["sitting_capacity"] or 0
        except OdooError as e:
            notes.append(f"Seats unavailable: {e}")
        fees = self._fee_groups(df, dt)
        rows = []
        for c in self.institutes():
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
        if not any(seats.values()):
            notes.append("No sitting capacity recorded for batches in this period.")
        notes.append("Enrolled = active students whose batch runs during the selected period.")
        return {"institutes": rows, "regions": list(regions.values()), "notes": notes}

    def staff(self) -> dict:
        groups = self.odoo.read_group("hr.employee", [], ["company_id"], ["company_id"])
        total = sum(g["__count"] for g in groups)
        ho = sum(g["__count"] for g in groups if _m2o_id(g["company_id"]) == self.ho)
        return {"total": total, "head_office": ho, "notes": []}

    def passouts(self) -> dict:
        base = int(self.map.data.get("students", {}).get("passouts_baseline", 0) or 0)
        try:
            n = self.odoo.search_count("sms.graduation.record", [("overall_status", "=", "completed")])
        except OdooError:
            n = 0
        return {"total": base + n, "recorded_in_odoo": n, "baseline": base,
                "notes": ["Pass-outs = historical baseline (mapping.yaml) + graduations completed in Odoo."]}

    # -- fees -------------------------------------------------------------------------------
    def _fee_groups(self, df: date, dt: date) -> dict:
        domain = [("move_type", "=", "out_invoice"), ("state", "=", "posted"), ("student_id", "!=", False),
                  ("invoice_date", ">=", df.isoformat()), ("invoice_date", "<=", dt.isoformat())]
        groups = self.odoo.read_group("account.move", domain,
                                      ["amount_total:sum", "amount_residual:sum"], ["student_id"])
        per_student = {_m2o_id(g["student_id"]): (g["amount_total"] or 0, g["amount_residual"] or 0)
                       for g in groups}
        students = {}
        if per_student:
            for s in self.odoo.search_read("op.student", [("id", "in", list(per_student))],
                                           ["institute_id", "trade"], context={"active_test": False}):
                students[s["id"]] = s
        by_inst = defaultdict(lambda: {"collected": 0.0, "pending": 0.0})
        by_course = defaultdict(lambda: {"collected": 0.0, "pending": 0.0})
        for sid, (total, residual) in per_student.items():
            s = students.get(sid, {})
            inst = _m2o_id(s.get("institute_id")) or 0
            course = _m2o_name(s.get("trade")) or "No trade"
            for bucket in (by_inst[inst], by_course[course]):
                bucket["collected"] += total - residual
                bucket["pending"] += residual
        return {"per_student": per_student, "by_institute": by_inst, "by_course": by_course}

    def fees(self, df: date, dt: date) -> dict:
        g = self._fee_groups(df, dt)
        names = {c["id"]: c["name"] for c in self.institutes()}

        def rows(d, label):
            out = []
            for k, v in d.items():
                billed = v["collected"] + v["pending"]
                out.append({"name": label(k), "collected": v["collected"], "pending": v["pending"],
                            "recovery": v["collected"] / billed if billed else None})
            return sorted(out, key=lambda r: r["name"])

        slabs = [{"slab": label, "students": 0, "amount": 0.0} for _, _, label in SLABS]
        for total, residual in g["per_student"].values():
            if residual <= 0:
                continue
            for i, (lo, hi, _) in enumerate(SLABS):
                if lo < residual <= hi or (i == 0 and residual <= hi):
                    slabs[i]["students"] += 1
                    slabs[i]["amount"] += residual
                    break
        collected = sum(v["collected"] for v in g["by_institute"].values())
        pending = sum(v["pending"] for v in g["by_institute"].values())
        return {
            "by_institute": rows(g["by_institute"], lambda k: names.get(k, "No institute")),
            "by_course": rows(g["by_course"], lambda k: k),
            "slabs": slabs,
            "totals": {"collected": collected, "pending": pending,
                       "recovery": collected / (collected + pending) if collected + pending else None,
                       "students_with_dues": sum(s["students"] for s in slabs),
                       "billed_students": len(g["per_student"])},
            "notes": ["Fees = posted student invoices (account.move with a student) dated in the period. "
                      "Pending = unpaid balance (amount_residual) of those invoices."],
        }

    # -- income & expenses ------------------------------------------------------------------
    def income(self, df: date, dt: date) -> dict:
        groups = self._lines(df, dt, INCOME_TYPES, ["account_id", "company_id"])
        accounts = self._account_info(list({_m2o_id(g["account_id"]) for g in groups}))
        names = self.map.income_names
        fallback = self._fallback("income_sources")
        table = {n: {"source": n, "institutes": 0.0, "head_office": 0.0} for n in names + [fallback]}
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            bucket = self.map.income_bucket(acc["code"]) or fallback
            side = "head_office" if _m2o_id(g["company_id"]) == self.ho else "institutes"
            table[bucket][side] += -(g["balance"] or 0)
        rows = [r for r in table.values() if r["institutes"] or r["head_office"] or r["source"] != fallback]
        notes = []
        if table[fallback]["institutes"] or table[fallback]["head_office"]:
            notes.append(f"Some income accounts are not mapped yet and show as '{fallback}'. "
                         "See /api/mapping/unmapped and config/mapping.yaml.")
        funds = self._funds(df, dt, notes)
        return {
            "sources": rows,
            "total": sum(r["institutes"] + r["head_office"] for r in rows),
            "head_office_total": sum(r["head_office"] for r in rows),
            **funds,
            "notes": notes,
        }

    def _fallback(self, key: str) -> str:
        # mapping.yaml stores the fallback name next to the bucket list
        raw = self.map.data.get(f"{key}_fallback")
        if raw:
            return raw
        return "Other income" if key == "income_sources" else "Other expenses"

    def _funds(self, df: date, dt: date, notes: list) -> dict:
        domain = [("state", "in", ["sale", "done"]), ("x_support_type", "!=", False),
                  ("date_order", ">=", f"{df.isoformat()} 00:00:00"), ("date_order", "<=", f"{dt.isoformat()} 23:59:59")]
        try:
            groups = self.odoo.read_group("sale.order", domain, ["amount_total:sum"], ["partner_id"])
        except OdooError as e:
            notes.append(f"Funds raised unavailable: {e}")
            return {"funds": [], "funds_national": 0, "funds_international": 0}
        pids = [_m2o_id(g["partner_id"]) for g in groups if g.get("partner_id")]
        partners = {p["id"]: p for p in self.odoo.search_read(
            "res.partner", [("id", "in", pids)], ["country_code", "is_company", "category_id"],
            context={"active_test": False})} if pids else {}
        tag_ids = sorted({t for p in partners.values() for t in p.get("category_id") or []})
        tags = {t["id"]: t["name"] for t in self.odoo.search_read(
            "res.partner.category", [("id", "in", tag_ids)], ["name"])} if tag_ids else {}
        home = self.map.data["donors"].get("home_country_code", "PK")
        cats: dict[tuple[str, str], float] = defaultdict(float)
        untagged = 0
        for g in groups:
            p = partners.get(_m2o_id(g.get("partner_id")), {})
            names = [tags[t] for t in p.get("category_id") or [] if t in tags]
            if not names:
                untagged += 1
            cat = self.map.donor_category(names, bool(p.get("is_company")))
            scope = "international" if p.get("country_code") and p["country_code"] != home else "national"
            cats[(cat, scope)] += g["amount_total"] or 0
        funds = [{"category": c, "scope": s, "amount": a} for (c, s), a in sorted(cats.items())]
        if untagged:
            notes.append(f"{untagged} donors have no category tag; they are classed as corporate or individual "
                         "by partner type. Donors with no country count as national.")
        return {"funds": funds,
                "funds_national": sum(f["amount"] for f in funds if f["scope"] == "national"),
                "funds_international": sum(f["amount"] for f in funds if f["scope"] == "international")}

    def _monthly(self, df: date, dt: date, extra: list | None = None) -> list[dict]:
        inc = self._lines(df, dt, INCOME_TYPES, ["date:month"], extra)
        exp = self._lines(df, dt, EXPENSE_TYPES, ["date:month"], extra)
        months = {m: {"month": m, "income": 0.0, "expenses": 0.0} for m in _months_between(df, dt)}
        for g in inc:
            months.setdefault(_month_key(g), {"month": _month_key(g), "income": 0.0, "expenses": 0.0})
            months[_month_key(g)]["income"] += -(g["balance"] or 0)
        for g in exp:
            months.setdefault(_month_key(g), {"month": _month_key(g), "income": 0.0, "expenses": 0.0})
            months[_month_key(g)]["expenses"] += g["balance"] or 0
        return [months[k] for k in sorted(months)]

    def monthly(self, df: date, dt: date) -> dict:
        return {"months": self._monthly(df, dt), "notes": []}

    def institute_net(self, df: date, dt: date) -> dict:
        inc = self._lines(df, dt, INCOME_TYPES, ["company_id"])
        exp = self._lines(df, dt, EXPENSE_TYPES, ["company_id"])
        i = {_m2o_id(g["company_id"]): -(g["balance"] or 0) for g in inc}
        e = {_m2o_id(g["company_id"]): g["balance"] or 0 for g in exp}
        rows = [{"id": c["id"], "institute": c["name"], "income": i.get(c["id"], 0.0), "expenses": e.get(c["id"], 0.0)}
                for c in self.institutes()]
        return {"institutes": rows, "notes": ["Head Office income and costs are not allocated to institutes."]}

    def trend(self, company_id: int, dt: date) -> dict:
        start = (dt.replace(day=1) - timedelta(days=330)).replace(day=1)
        name = next((c["name"] for c in self.companies() if c["id"] == company_id), str(company_id))
        return {"institute": name, "months": self._monthly(start, dt, [("company_id", "=", company_id)]),
                "notes": []}

    def expenses(self, df: date, dt: date) -> dict:
        groups = self._lines(df, dt, EXPENSE_TYPES, ["account_id"])
        accounts = self._account_info([_m2o_id(g["account_id"]) for g in groups])
        fallback = self._fallback("expense_categories")
        table = {n: 0.0 for n in self.map.expense_names + [fallback]}
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            table[self.map.expense_bucket(acc["code"]) or fallback] += g["balance"] or 0
        salary = self.map.salary_categories
        rows = [{"category": k, "amount": v, "salary": k in salary} for k, v in table.items() if v]
        total = sum(table.values())
        enrolled = sum(r["enrolled"] for r in self.strength(df, dt)["institutes"])
        months = max(1, len(_months_between(df, dt)))
        notes = []
        if table[fallback]:
            notes.append(f"Some expense accounts are not mapped yet and show as '{fallback}'.")
        return {"categories": rows, "total": total, "salaries": sum(r["amount"] for r in rows if r["salary"]),
                "cost_per_student_month": total / enrolled / months if enrolled else None, "notes": notes}

    def purchases(self, df: date, dt: date) -> dict:
        domain = [("state", "in", ["purchase", "done"]),
                  ("date_approve", ">=", f"{df.isoformat()} 00:00:00"),
                  ("date_approve", "<=", f"{dt.isoformat()} 23:59:59")]
        groups = self.odoo.read_group("purchase.order", domain, ["amount_total:sum"], ["partner_id"])
        rows = sorted(({"vendor": _m2o_name(g["partner_id"]) or "Unknown", "orders": g["__count"],
                        "amount": g["amount_total"] or 0} for g in groups), key=lambda r: -r["amount"])
        return {"vendors": rows[:12], "total": sum(r["amount"] for r in rows), "vendor_count": len(rows),
                "notes": ["Confirmed purchase orders (state Purchase Order or Locked), by approval date."]}

    # -- balance sheet ------------------------------------------------------------------
    def balance(self, as_of: date) -> dict:
        types = ["asset_receivable", "asset_cash", "asset_current", "asset_non_current", "asset_prepayments",
                 "asset_fixed", "liability_payable", "liability_credit_card", "liability_current",
                 "liability_non_current", "equity", "equity_unaffected"]
        groups = self._lines(None, as_of, types, ["account_id"])
        accounts = self._account_info([_m2o_id(g["account_id"]) for g in groups])
        bs = self.map.data["balance_sheet"]
        assets = {b["name"]: 0.0 for b in bs["assets"]}
        liabs = {b["name"]: 0.0 for b in bs["liabilities"]}
        for g in groups:
            acc = accounts[_m2o_id(g["account_id"])]
            bal = g["balance"] or 0
            line = None
            for side, store, sign in (("liabilities", liabs, -1), ("assets", assets, 1)):
                b = Mapping._match([x for x in bs[side] if x.get("prefixes")], acc["code"], None)
                if b:
                    line = (store, b["name"], sign)
                    break
            if not line:
                for side, store, sign in (("liabilities", liabs, -1), ("assets", assets, 1)):
                    b = Mapping._match([x for x in bs[side] if x.get("account_types")], "", acc["account_type"])
                    if b:
                        line = (store, b["name"], sign)
                        break
            if line:
                store, name, sign = line
                store[name] += sign * bal
        free = sum(assets[b["name"]] for b in bs["assets"] if b.get("free_cash"))
        restricted = sum(liabs[b["name"]] for b in bs["liabilities"] if b.get("restricted"))
        last3 = self._monthly((as_of.replace(day=1) - timedelta(days=62)).replace(day=1), as_of)
        avg_exp = sum(m["expenses"] for m in last3) / max(1, len(last3))
        ta, tl = sum(assets.values()), sum(liabs.values())
        return {
            "assets": [{"line": k, "amount": v} for k, v in assets.items() if v],
            "liabilities": [{"line": k, "amount": v} for k, v in liabs.items() if v],
            "total_assets": ta, "total_liabilities": tl, "net_assets": ta - tl,
            "free_cash": free - restricted,
            "runway_months": (free - restricted) / avg_exp if avg_exp else None,
            "notes": ["Lines without account prefixes in mapping.yaml fall back to Odoo account types."],
        }

    # -- mapping helper ------------------------------------------------------------------
    def unmapped(self, df: date, dt: date) -> dict:
        out = {}
        for key, types, fn in (("income", INCOME_TYPES, self.map.income_bucket),
                               ("expenses", EXPENSE_TYPES, self.map.expense_bucket)):
            groups = self._lines(df, dt, types, ["account_id"])
            accounts = self._account_info([_m2o_id(g["account_id"]) for g in groups])
            out[key] = sorted(
                ({"code": accounts[_m2o_id(g["account_id"])]["code"],
                  "name": accounts[_m2o_id(g["account_id"])]["name"],
                  "amount": abs(g["balance"] or 0)}
                 for g in groups if not fn(accounts[_m2o_id(g["account_id"])]["code"])),
                key=lambda r: -r["amount"])
        return out
