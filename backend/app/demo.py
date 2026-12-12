"""Demo data provider.

Reproduces the figures in "Hunar Foundation Management Dashboard (Draft 29-10-2026)"
so the app can be reviewed before live Odoo access is set up. Every response is
marked demo=True and the UI shows a "Demo data" banner.

Where the deck gives only a total, per-institute values are spread with fixed
weights so the totals match the deck. They are illustrative, not real.
"""
from __future__ import annotations

from datetime import date

M = 1_000_000

INSTITUTES = [
    # id, name, region, city
    (2, "THF-AMTI (Taiser Town)", "Sindh", "Karachi"),
    (3, "THF-DMSTI (Tariq Road)", "Sindh", "Karachi"),
    (4, "THF-HKTI (Vita Chowrangi)", "Sindh", "Karachi"),
    (5, "THF-RAAS (Korangi Creek)", "Sindh", "Karachi"),
    (6, "THF-HAKTI (Rashiabad)", "Sindh", "Karachi"),
    (7, "THF-EIC (Korangi)", "Sindh", "Karachi"),
    (8, "THF-SNTI (Korangi)", "Sindh", "Karachi"),
    (9, "THF-CVI (Saddar)", "Sindh", "Karachi"),
    (10, "THF-SZAKATI (Orangi)", "Sindh", "Karachi"),
    (11, "THH-FFHTI (Allahwala Town)", "Sindh", "Karachi"),
    (12, "THF-CVSS", "Sindh", "Karachi"),
    (13, "THF-FAASTI (Lahore)", "Punjab", "Lahore"),
    (14, "THF-PTTI (Multan)", "Punjab", "Multan"),
    (15, "THF-SDAMKTI (Kharian)", "Punjab", "Kharian"),
    (16, "THF-ZTI (Burewala)", "Punjab", "Burewala"),
    (17, "THF-Rawat", "Punjab", "Rawat"),
    (18, "THF-CTTI (Rawalpindi)", "Punjab", "Rawalpindi"),
    (19, "RDMCTI (Nokkundi)", "Balochistan", "Nokkundi"),
]

# weights per institute (sum per region is normalised later)
_W = [1.0, 1.2, 0.9, 0.8, 0.7, 1.1, 0.9, 1.0, 0.8, 0.9, 0.7, 1.2, 1.0, 0.8, 0.9, 0.7, 1.1, 1.0]

REGION_TOTALS = {  # seats, enrolled
    "Sindh": (5757, 4356),
    "Punjab": (2000, 1180),
    "Balochistan": (360, 282),
}

COURSES = [
    "Advanced Web Application Development", "Amazon Virtual Assistant", "Auto Electrician",
    "Basic Nursing Assistant", "CIT", "Computer Graphics - Print",
    "Customer Services & Sales Representative", "Digital Marketing & SEO", "Dress Making (Level-2)",
    "Fashion Designing", "General Electrician", "Graphic Designing & Video Editing",
    "Hair & Beauty Services", "Hospitality Expert", "Industrial Electrician", "Motorcycle Mechanic",
    "Social Media Marketing Expert", "Solar Technician", "Web Designing & Development",
]

FEES_COLLECTED = 65.3 * M
FEES_PENDING = 16.2 * M


def _spread(total: float, weights: list[float]) -> list[float]:
    s = sum(weights)
    vals = [total * w / s for w in weights]
    return vals


def _spread_int(total: int, weights: list[float]) -> list[int]:
    raw = _spread(total, weights)
    out = [int(v) for v in raw]
    rem = total - sum(out)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)
    for i in order[:rem]:
        out[i] += 1
    return out


def _strength_rows() -> list[dict]:
    rows = []
    for region, (seats, enrolled) in REGION_TOTALS.items():
        idx = [i for i, ins in enumerate(INSTITUTES) if ins[2] == region]
        w = [_W[i] for i in idx]
        s = _spread_int(seats, w)
        e = _spread_int(enrolled, [x * (1 + 0.05 * ((k % 3) - 1)) for k, x in enumerate(w)])
        for k, i in enumerate(idx):
            iid, name, reg, city = INSTITUTES[i]
            rows.append({"id": iid, "institute": name, "region": reg, "city": city,
                         "seats": s[k], "enrolled": min(e[k], s[k])})
    rows.sort(key=lambda r: r["id"])
    return rows


def _fee_rows_by_institute() -> list[dict]:
    lowest = {  # from slide 4: pending, recovery
        "THF-AMTI (Taiser Town)": (0.9 * M, 0.75),
        "THF-DMSTI (Tariq Road)": (1.1 * M, 0.75),
        "THF-FAASTI (Lahore)": (1.7 * M, 0.77),
        "THF-SDAMKTI (Kharian)": (1.0 * M, 0.78),
    }
    strength = _strength_rows()
    fixed_pending = sum(p for p, _ in lowest.values())
    fixed_collected = sum(p / (1 - r) * r for p, r in lowest.values())
    others = [r for r in strength if r["institute"] not in lowest]
    w = [r["enrolled"] for r in others]
    pend = dict(zip([r["institute"] for r in others], _spread(FEES_PENDING - fixed_pending, w)))
    coll = dict(zip([r["institute"] for r in others], _spread(FEES_COLLECTED - fixed_collected, w)))
    rows = []
    for r in strength:
        name = r["institute"]
        if name in lowest:
            p, rec = lowest[name]
            c = p / (1 - rec) * rec
        else:
            p, c = pend[name], coll[name]
        rows.append({"name": name, "collected": round(c), "pending": round(p)})
    return rows


def _fee_rows_by_course() -> list[dict]:
    top = {
        "Advanced Web Application Development": (1.8 * M, 0.80),
        "Amazon Virtual Assistant": (1.6 * M, 0.79),
        "CIT": (1.5 * M, 0.79),
        "Computer Graphics - Print": (1.1 * M, 0.79),
    }
    rest = [c for c in COURSES if c not in top]
    w = [1.0 - 0.03 * i for i in range(len(rest))]
    p_left = FEES_PENDING - sum(p for p, _ in top.values())
    c_left = FEES_COLLECTED - sum(p / (1 - r) * r for p, r in top.values())
    pend = dict(zip(rest, _spread(p_left, w)))
    coll = dict(zip(rest, _spread(c_left, w)))
    rows = []
    for c in COURSES:
        if c in top:
            p, rec = top[c]
            col = p / (1 - rec) * rec
        else:
            p, col = pend[c], coll[c]
        rows.append({"name": c, "collected": round(col), "pending": round(p)})
    return rows


def _with_recovery(rows: list[dict]) -> list[dict]:
    for r in rows:
        billed = r["collected"] + r["pending"]
        r["recovery"] = r["collected"] / billed if billed else None
    return rows


INCOME_SOURCES = [  # source, at institutes, at head office
    ("Donations", 60.0 * M, 98.0 * M),
    ("Zakat", 42.0 * M, 48.0 * M),
    ("Student sponsorships", 70.8 * M, 0),
    ("Course fees", 55.3 * M, 0),
    ("Admission fees", 10.0 * M, 0),
    ("Bank savings profit", 5.0 * M, 13.8 * M),
    ("TDR & investments", 0, 9.4 * M),
    ("Rental & other", 10.0 * M, 3.1 * M),
]

FUNDS = [  # category, amount, scope
    ("Corporate donors", 80.1 * M, "national"),
    ("Individual philanthropists", 63.4 * M, "national"),
    ("Zakat givers", 90.1 * M, "national"),
    ("Government & TEVTA partners", 20.0 * M, "national"),
    ("Overseas Pakistanis", 43.4 * M, "international"),
    ("International foundations", 26.7 * M, "international"),
    ("International CSR", 10.0 * M, "international"),
]

MONTHLY = [  # month, income, expenses (nets match slide 9)
    ("2026-07", 91.7 * M, 90.0 * M),
    ("2026-08", 98.0 * M, 91.5 * M),
    ("2026-09", 94.6 * M, 92.3 * M),
    ("2026-10", 141.1 * M, 91.5 * M),
]

EXPENSES = [  # category, amount, salary
    ("Faculty & staff salaries (Inst.)", 140.0 * M, True),
    ("Training consumables (Inst.)", 50.0 * M, False),
    ("HO salaries & benefits (HO)", 51.0 * M, True),
    ("Utilities & maintenance (Inst.)", 33.0 * M, False),
    ("Student stipends & transport (Inst.)", 22.0 * M, False),
    ("Equipment purchases (Inst.)", 30.0 * M, False),
    ("Admin, rent & utilities (HO)", 22.3 * M, False),
    ("Fundraising & donor care (HO)", 9.0 * M, False),
    ("IT, Odoo & systems (HO)", 8.0 * M, False),
]

VENDORS = [  # vendor, POs, amount
    ("Askari Guards (PVT) LTD", 88, 20.9 * M),
    ("Spark Light Trading", 105, 14.2 * M),
    ("Newlife Network", 42, 11.2 * M),
    ("Studio Teen", 13, 9.3 * M),
    ("Al Naseeb Traders", 25, 8.2 * M),
    ("ARKS", 19, 7.5 * M),
    ("Smart Solution", 31, 6.6 * M),
    ("A.M ENTERPRISES", 22, 6.0 * M),
    ("Qalander Pak Pakwan Centre", 48, 5.2 * M),
    ("Brand Navigators (SMC)", 9, 4.6 * M),
]

ASSETS = [
    ("Land & buildings", 1852.0 * M), ("Workshop machinery & tools", 418.0 * M),
    ("IT equipment & labs", 46.0 * M), ("Vehicles", 38.0 * M), ("Furniture & fixtures", 29.0 * M),
    ("TDRs & savings certificates", 380.0 * M), ("Bank & cash", 215.0 * M),
    ("Donor pledges receivable", 42.0 * M), ("Student fee receivables", 16.2 * M),
]
LIABILITIES = [
    ("Vendor payables", 27.4 * M), ("Restricted funds unspent (zakat, grants)", 124.0 * M),
    ("Gratuity & provident fund", 98.0 * M), ("Accrued salaries", 26.0 * M),
    ("Security deposits", 6.0 * M),
]

INSTITUTE_NET_OCT = [1653291, 6507463, 2253877, 2854462]  # repeating pattern on slide 10/11

SLABS = [  # slab, students, amount
    ("0 – 10,000", 800, 5.8 * M), ("10,001 – 20,000", 600, 5.8 * M),
    ("20,001 – 30,000", 200, 2.0 * M), ("30,001 – 40,000", 100, 1.4 * M),
    ("40,001 – 50,000", 50, 0.9 * M), ("Above 50,000", 20, 0.3 * M),
]


# ---------------------------------------------------------------------------------------
# Synthetic detail for drill-downs and the accounting views (demo only)

FIRST = ["Ali", "Ayesha", "Bilal", "Fatima", "Hamza", "Hina", "Imran", "Kashif", "Maryam", "Muhammad",
         "Nadia", "Omar", "Rabia", "Saad", "Sana", "Tariq", "Usman", "Zainab", "Zubair", "Amna"]
LAST = ["Ahmed", "Khan", "Siddiqui", "Qureshi", "Malik", "Shaikh", "Baloch", "Butt", "Raza", "Hussain",
        "Iqbal", "Javed", "Abbasi", "Memon", "Chaudhry"]
DONORS = ["Engro Foundation", "Habib Bank CSR", "Lucky Cement", "Dawood Foundation", "Packages Ltd",
          "Systems Ltd", "Meezan Bank", "Interloop", "K-Electric CSR", "Pak Suzuki"]
BANKS = [("100101", "Meezan Bank - Current"), ("100102", "HBL - Zakat Account"), ("100103", "Bank Alfalah - Donations"),
         ("100104", "MCB - Payroll"), ("100105", "Faysal Bank - Savings"), ("100201", "Petty cash - Institutes")]
AGING_LABELS = ["Not due", "1–30 days", "31–60 days", "61–90 days", "Over 90 days"]
DEFAULT_DF = date(2026, 7, 1)


def _rng(*key):
    import random
    return random.Random("|".join(map(str, key)))


def _person(i: int) -> str:
    return f"{FIRST[i * 7 % len(FIRST)]} {LAST[i * 11 % len(LAST)]}"


def _amounts(n: int, total: float, seed) -> list[float]:
    r = _rng("amt", seed)
    w = [r.uniform(0.3, 1.7) for _ in range(n)]
    s = sum(w) or 1
    return [round(total * x / s) for x in w]


def _iso_months(df: date, dt: date) -> list[str]:
    out, y, m = [], df.year, df.month
    while (y, m) <= (dt.year, dt.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class DemoProvider:
    mode = "demo"
    HO = 1

    # -- scaling so filters visibly respond ------------------------------------------------
    @staticmethod
    def _sel(q) -> list[tuple]:
        return [i for i in INSTITUTES if not q.cids or i[0] in q.cids]

    def _inst_share(self, q) -> float:
        rows = _strength_rows()
        tot = sum(r["enrolled"] for r in rows)
        return sum(r["enrolled"] for r in rows if not q.cids or r["id"] in q.cids) / tot

    def _ho_on(self, q) -> bool:
        return not q.cids or self.HO in q.cids

    @staticmethod
    def _pf(q) -> float:
        """Period factor: the deck covers Jul–Oct 2026 (4 months); other periods vary a little."""
        base = q.months / 4
        if q.df == DEFAULT_DF:
            return base
        return base * (0.86 + (q.df.toordinal() // 28 % 9) / 50)

    def meta(self) -> dict:
        return {
            "mode": self.mode, "odoo_url": "",
            "head_office": {"id": self.HO, "name": "THF Head Office"},
            "fiscal_year_start_month": 7,
            "default_period": {"date_from": "2026-07-01", "date_to": "2026-10-31"},
            "institutes": [{"id": i[0], "name": i[1], "region": i[2], "city": i[3]} for i in INSTITUTES],
        }

    # -- students ----------------------------------------------------------------------
    def strength(self, q) -> dict:
        rows = [r for r in _strength_rows() if not q.cids or r["id"] in q.cids]
        pf = 1 if q.df == DEFAULT_DF else 0.95
        fees = {r["name"]: r for r in _fee_rows_by_institute()}
        for r in rows:
            r["enrolled"] = round(r["enrolled"] * pf)
            f = fees[r["institute"]]
            r["collected"], r["pending"] = f["collected"] * self._pf(q), f["pending"] * self._pf(q)
        regions = {}
        for r in rows:
            g = regions.setdefault(r["region"], {"region": r["region"], "institutes": 0, "seats": 0,
                                                 "enrolled": 0, "collected": 0, "pending": 0})
            g["institutes"] += 1
            for k in ("seats", "enrolled", "collected", "pending"):
                g[k] += r[k]
        share = self._inst_share(q)
        w = [1.0 - 0.04 * i for i in range(len(COURSES))]
        by_course = [{"course": c, "trade_id": 100 + k, "enrolled": n}
                     for k, (c, n) in enumerate(zip(COURSES, _spread_int(round(sum(r["enrolled"] for r in rows)), w)))]
        return {"institutes": rows, "regions": list(regions.values()),
                "by_course": sorted(by_course, key=lambda r: -r["enrolled"]), "notes": []} if share else \
            {"institutes": [], "regions": [], "by_course": [], "notes": []}

    def staff(self, cids=None) -> dict:
        if not cids:
            return {"total": 459, "head_office": 79, "notes": []}
        q = type("Qs", (), {"cids": cids})()
        inst = round(380 * self._inst_share(q))
        ho = 79 if self.HO in cids else 0
        return {"total": inst + ho, "head_office": ho, "notes": []}

    def passouts(self, cids=None) -> dict:
        return {"total": 55000, "recorded_in_odoo": 0, "baseline": 55000, "notes": []}

    # -- fees --------------------------------------------------------------------------
    def fees(self, q) -> dict:
        names = {i[1] for i in self._sel(q)}
        ids = {i[1]: i[0] for i in INSTITUTES}
        pf = self._pf(q)
        by_inst = _with_recovery([{**r, "institute_id": ids[r["name"]], "collected": r["collected"] * pf,
                                   "pending": r["pending"] * pf}
                                  for r in _fee_rows_by_institute() if r["name"] in names])
        share = self._inst_share(q)
        by_course = _with_recovery([{**r, "trade_id": 100 + k, "collected": r["collected"] * pf * share,
                                     "pending": r["pending"] * pf * share}
                                    for k, r in enumerate(_fee_rows_by_course())])
        slabs = [{"slab": s, "index": k, "students": round(n * share), "amount": a * share * pf}
                 for k, (s, n, a) in enumerate(SLABS)]
        collected = sum(r["collected"] for r in by_inst)
        pending = sum(r["pending"] for r in by_inst)
        return {"by_institute": by_inst, "by_course": by_course, "slabs": slabs,
                "totals": {"collected": collected, "pending": pending,
                           "recovery": collected / (collected + pending) if collected + pending else None,
                           "students_with_dues": sum(s["students"] for s in slabs),
                           "billed_students": round(5818 * share)},
                "notes": []}

    # -- income ------------------------------------------------------------------------
    def income(self, q) -> dict:
        s, pf, ho = self._inst_share(q), self._pf(q), self._ho_on(q)
        rows = [{"source": n, "institutes": a * s * pf, "head_office": b * pf if ho else 0}
                for n, a, b in INCOME_SOURCES]
        k = (s * 0.5 + (0.5 if ho else 0)) * pf
        funds = [{"category": c, "amount": a * k, "scope": sc, "donors": round(a / M * 3 * k) + 1}
                 for c, a, sc in FUNDS]
        top = [{"donor": d, "partner_id": 500 + i, "gifts": 3 + i % 5, "amount": (14 - i) * 1.9 * M * k}
               for i, d in enumerate(DONORS)]
        types = [{"type": "donation", "gifts": round(812 * k), "amount": 158.0 * M * k},
                 {"type": "zakat", "gifts": round(640 * k), "amount": 90.1 * M * k},
                 {"type": "sponsorship", "gifts": round(355 * k), "amount": 70.8 * M * k},
                 {"type": "grant", "gifts": round(12 * k), "amount": 14.8 * M * k}]
        return {"sources": rows, "total": sum(r["institutes"] + r["head_office"] for r in rows),
                "head_office_total": sum(r["head_office"] for r in rows), "funds": funds,
                "funds_national": sum(f["amount"] for f in funds if f["scope"] == "national"),
                "funds_international": sum(f["amount"] for f in funds if f["scope"] == "international"),
                "support_types": types, "top_donors": top, "donor_count": round(1850 * k), "notes": []}

    def _month_rows(self, q, k: float = 1.0) -> list[dict]:
        out = []
        for i, m in enumerate(_iso_months(q.df, q.dt)):
            base = MONTHLY[(int(m[5:]) - 7) % 4]
            r = _rng("month", m)
            f = 1 if m.startswith("2026-0") and int(m[5:]) >= 7 or m == "2026-10" else r.uniform(0.84, 1.02)
            out.append({"month": m, "income": base[1] * f * k, "expenses": base[2] * (0.97 + 0.03 * f) * k})
        return out

    def _k(self, q) -> float:
        return self._inst_share(q) * 0.6 + (0.4 if self._ho_on(q) else 0)

    def monthly(self, q) -> dict:
        return {"months": self._month_rows(q, self._k(q)), "notes": []}

    def institute_net(self, q) -> dict:
        rows = []
        w = [_W[i] for i in range(len(INSTITUTES))]
        exps = _spread(MONTHLY[-1][2] * 0.7 * q.months, w)
        for k, (iid, name, region, _) in enumerate(INSTITUTES):
            if q.cids and iid not in q.cids:
                continue
            net = INSTITUTE_NET_OCT[k % 4] * q.months * (1 if k % 5 else -0.15)
            rows.append({"id": iid, "institute": name, "region": region, "income": exps[k] + net, "expenses": exps[k]})
        ho = {"id": self.HO, "institute": "THF Head Office", "income": 172.3 * M * self._pf(q),
              "expenses": 90.3 * M * self._pf(q)} if self._ho_on(q) else None
        return {"institutes": rows, "head_office": ho, "notes": []}

    def trend(self, company_id: int, date_to: date) -> dict:
        months = ["2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04",
                  "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
        idx = next((k for k, i in enumerate(INSTITUTES) if i[0] == company_id), 1)
        base = 4.2 * M * _W[idx]
        rows = []
        for k, m in enumerate(months):
            exp = base * (1 + 0.02 * (k % 3))
            rows.append({"month": m, "income": exp + INSTITUTE_NET_OCT[k % 4], "expenses": exp})
        return {"institute": INSTITUTES[idx][1], "months": rows, "notes": []}

    # -- expenses / purchases ---------------------------------------------------------------
    def expenses(self, q) -> dict:
        s, ho, pf = self._inst_share(q), self._ho_on(q), self._pf(q)
        rows = [{"category": c, "amount": a * pf * ((1 if ho else 0) if "(HO)" in c else s), "salary": sal}
                for c, a, sal in EXPENSES]
        rows = [r for r in rows if r["amount"]]
        total = sum(r["amount"] for r in rows)
        enrolled = sum(r["enrolled"] for r in self.strength(q)["institutes"])
        return {"categories": rows, "total": total, "salaries": sum(r["amount"] for r in rows if r["salary"]),
                "cost_per_student_month": total / enrolled / q.months if enrolled else None, "notes": []}

    def purchases(self, q) -> dict:
        k = self._k(q) * self._pf(q)
        rows = [{"vendor": v, "partner_id": 300 + i, "orders": max(1, round(n * k)), "amount": a * k}
                for i, (v, n, a) in enumerate(VENDORS)]
        total = sum(r["amount"] for r in rows)
        return {"vendors": rows, "total": total, "vendor_count": 64, "orders": sum(r["orders"] for r in rows),
                "top5_share": sum(r["amount"] for r in rows[:5]) / total if total else None, "notes": []}

    # -- accounting -----------------------------------------------------------------------
    def _accounts_for(self, bucket_type: str, bucket: str, amount: float) -> list[dict]:
        r = _rng("acc", bucket_type, bucket)
        n = 2 + r.randint(1, 4)
        prefix = {"income": "4", "expense": "5", "pnl": "5", "assets": "1", "liabilities": "2", "cash": "1001"}[bucket_type]
        amts = _amounts(n, amount, (bucket_type, bucket))
        out = []
        for i in range(n):
            code = f"{prefix}{r.randint(10000, 99999):05d}{i}"
            out.append({"account_id": int(code[-6:]) * 10 + i, "code": code,
                        "name": f"{bucket} – {['General', 'Institutes', 'Head Office', 'Restricted', 'Projects', 'Other'][i % 6]}",
                        "amount": amts[i]})
        return out

    def pnl(self, q) -> dict:
        prev = q.previous()
        inc, inc_p = self.income(q), self.income(prev)
        exp, exp_p = self.expenses(q), self.expenses(prev)
        sections = []
        rows = []
        for a, b in zip(inc["sources"], inc_p["sources"]):
            cur, old = a["institutes"] + a["head_office"], b["institutes"] + b["head_office"]
            for acc, accp in zip(self._accounts_for("income", a["source"], cur),
                                 self._accounts_for("income", a["source"], old)):
                rows.append({**acc, "current": acc["amount"], "previous": accp["amount"]})
        sections.append({"section": "Income", "sign": -1, "accounts": sorted(rows, key=lambda r: -r["current"])})
        groups = {"Cost of revenue": ["Training consumables (Inst.)", "Student stipends & transport (Inst.)"],
                  "Depreciation": [], "Operating expenses": None}
        cur_e = {r["category"]: r["amount"] for r in exp["categories"]}
        old_e = {r["category"]: r["amount"] for r in exp_p["categories"]}
        for name in ("Cost of revenue", "Operating expenses", "Depreciation"):
            rows = []
            if name == "Depreciation":
                d = 6.2 * M * self._pf(q) * self._k(q)
                rows = [{"account_id": 5900001, "code": "590001", "name": "Depreciation – buildings & machinery",
                         "current": d, "previous": d * 0.97}]
            else:
                cats = groups[name] or [c for c in cur_e if c not in groups["Cost of revenue"]]
                for c in cats:
                    if c not in cur_e:
                        continue
                    for acc, accp in zip(self._accounts_for("expense", c, cur_e[c]),
                                         self._accounts_for("expense", c, old_e.get(c, 0))):
                        rows.append({**acc, "current": acc["amount"], "previous": accp["amount"]})
            sections.append({"section": name, "sign": 1, "accounts": sorted(rows, key=lambda r: -r["current"])})
        for s in sections:
            s["current"] = sum(r["current"] for r in s["accounts"])
            s["previous"] = sum(r["previous"] for r in s["accounts"])
        net_c = sections[0]["current"] - sum(s["current"] for s in sections[1:])
        net_p = sections[0]["previous"] - sum(s["previous"] for s in sections[1:])
        return {"sections": sections, "period": q.as_dict(), "previous_period": prev.as_dict(),
                "net": {"current": net_c, "previous": net_p}, "notes": []}

    def balance(self, as_of: date, cids=None) -> dict:
        q = type("Qs", (), {"cids": cids})()
        k = 1 if not cids else self._k(q)
        assets = [{"line": n, "amount": a * k} for n, a in ASSETS]
        liabs = [{"line": n, "amount": a * k} for n, a in LIABILITIES]
        for side, rows in (("assets", assets), ("liabilities", liabs)):
            for r in rows:
                r["accounts"] = self._accounts_for(side, r["line"], r["amount"])
        ta, tl = sum(a["amount"] for a in assets), sum(l["amount"] for l in liabs)
        free_cash = (380.0 * M + 215.0 * M - 124.0 * M) * k
        burn = sum(e for _, _, e in MONTHLY) / len(MONTHLY) * k
        return {"as_of": as_of.isoformat(), "assets": assets, "liabilities": liabs, "total_assets": ta,
                "total_liabilities": tl, "net_assets": ta - tl, "free_cash": free_cash, "monthly_burn": burn,
                "runway_months": free_cash / burn, "notes": []}

    def cash(self, q) -> dict:
        k = self._k(q)
        months = [{"month": m["month"], "inflow": m["income"] * 1.04, "outflow": m["expenses"] * 1.02}
                  for m in self._month_rows(q, k)]
        inflow, outflow = sum(m["inflow"] for m in months), sum(m["outflow"] for m in months)
        closing_total = 215.0 * M * k
        w = [0.34, 0.22, 0.18, 0.12, 0.11, 0.03]
        rows = []
        for (code, name), x in zip(BANKS, w):
            closing = closing_total * x
            rows.append({"account_id": int(code), "code": code, "name": name, "inflow": inflow * x,
                         "outflow": outflow * x, "closing": closing, "opening": closing - inflow * x + outflow * x})
        return {"accounts": rows, "months": months, "opening": sum(r["opening"] for r in rows),
                "closing": closing_total, "inflow": inflow, "outflow": outflow, "notes": []}

    def aging(self, as_of: date, cids=None, kind: str = "receivable") -> dict:
        q = type("Qs", (), {"cids": cids})()
        if kind == "receivable":
            total, split, names = 16.2 * M * self._inst_share(q), [0.31, 0.27, 0.18, 0.11, 0.13], \
                [_person(i) for i in range(20)]
        else:
            total, split, names = 27.4 * M * self._k(q), [0.46, 0.29, 0.13, 0.07, 0.05], [v for v, _, _ in VENDORS]
        buckets = [{"bucket": l, "index": i, "amount": total * s, "items": round(total * s / (9000 if kind == "receivable" else 180000)) + 1}
                   for i, (l, s) in enumerate(zip(AGING_LABELS, split))]
        partners = []
        for i, n in enumerate(names):
            r = _rng("aging", kind, n)
            amt = total * (0.09 if kind == "payable" else 0.004) * (1.6 - i * 0.07)
            b = [amt * x for x in _amounts(5, 1000, (kind, n))]
            b = [v / 1000 for v in b]
            partners.append({"partner": n, "partner_id": 300 + i if kind == "payable" else 9000 + i,
                             "buckets": b, "total": sum(b)})
        return {"kind": kind, "as_of": as_of.isoformat(), "buckets": buckets, "partners": partners,
                "total": total, "overdue": total * (1 - split[0]), "notes": []}

    def budget(self, q) -> dict:
        exp = self.expenses(q)
        lines = []
        for r in exp["categories"]:
            rr = _rng("budget", r["category"])
            planned = r["amount"] * rr.uniform(0.92, 1.15)
            lines.append({"line": r["category"], "planned": planned, "actual": r["amount"],
                          "used": r["amount"] / planned})
        return {"available": True, "lines": lines, "planned": sum(l["planned"] for l in lines),
                "actual": sum(l["actual"] for l in lines), "notes": []}

    def approvals(self, cids=None) -> dict:
        items = [
            ("account.move", "waitingfirstapproval", "in_invoice", "Vendor bills: Waiting first approval", 23, 8.4 * M),
            ("account.move", "waitingfinalapproval", "in_invoice", "Vendor bills: Waiting final approval", 11, 5.1 * M),
            ("account.move", "waitingfirstapproval", "entry", "Journal entries & payments: Waiting first approval", 17, 12.6 * M),
            ("account.move", "waiting_for_CEO", "entry", "Journal entries & payments: Salary: waiting CEO", 2, 31.8 * M),
            ("purchase.order", "to_approve", None, "Purchase orders: PO to approve", 9, 3.7 * M),
            ("purchase.request", "to_approve", None, "Purchase requests: Request to approve", 14, 0),
        ]
        out = [{"model": m, "state": s, "move_type": mt, "label": l, "count": c, "amount": a}
               for m, s, mt, l, c, a in items]
        return {"items": out, "total": sum(i["count"] for i in out), "notes": []}

    def unmapped(self, q) -> dict:
        return {"income": [], "expenses": [], "notes": ["Only available in live mode."]}

    # -- drill-down (synthetic) ---------------------------------------------------------------
    def drill(self, kind: str, p: dict, q, offset: int = 0, limit: int = 50, search: str = "") -> dict:
        fn = getattr(self, f"_drill_{kind}", None)
        if not fn:
            raise ValueError(f"Unknown drill kind: {kind}")
        title, columns, rows, money = fn(p, q)
        if search:
            s = search.lower()
            rows = [r for r in rows if any(s in str(v).lower() for k, v in r.items() if not k.startswith("_"))]
        total = sum(r.get(money) or 0 for r in rows) if money else None
        return {"kind": kind, "title": title, "columns": columns, "rows": rows[offset:offset + limit],
                "total_count": len(rows), "sum": total, "demo": True}

    def _bucket_amount(self, p, q) -> float:
        bt, name = p.get("bucket_type"), p.get("bucket")
        if bt == "income":
            r = next((r for r in self.income(q)["sources"] if r["source"] == name), None)
            return (r["institutes"] + r["head_office"]) if r else 0
        if bt == "expense":
            return next((r["amount"] for r in self.expenses(q)["categories"] if r["category"] == name), 0)
        if bt == "pnl":
            return next((s["current"] for s in self.pnl(q)["sections"] if s["section"] == name), 0)
        if bt in ("assets", "liabilities"):
            return next((r["amount"] for r in self.balance(q.dt, q.cids)[bt] if r["line"] == name), 0)
        if bt == "cash":
            return self.cash(q)["closing"]
        return 0

    def _drill_accounts(self, p, q):
        bt = p.get("bucket_type", "income")
        accs = self._accounts_for("expense" if bt == "pnl" else bt, p.get("bucket", ""), self._bucket_amount(p, q))
        rows = [{"_id": a["account_id"], "_drill": {"kind": "lines", "params": {
            "account_id": a["account_id"], "account": f"{a['code']} {a['name']}", "amount": a["amount"]}},
            "code": a["code"], "account": a["name"], "entries": 20 + a["account_id"] % 140, "amount": a["amount"]}
            for a in accs]
        return p.get("bucket", "Accounts"), [
            {"key": "code", "label": "Code"}, {"key": "account", "label": "Account"},
            {"key": "entries", "label": "Entries", "type": "int"},
            {"key": "amount", "label": "Amount", "type": "money"}], rows, "amount"

    def _drill_lines(self, p, q):
        amount = float(p.get("amount") or 0)
        if not amount and p.get("bucket_type"):
            amount = self._bucket_amount(p, q)
        if not amount and p.get("month"):
            m = next((m for m in self._month_rows(q, self._k(q)) if m["month"] == p["month"]), None)
            amount = (m or {}).get("income" if p.get("types", "").startswith("income") else "expenses", 0)
        if not amount and p.get("company_id"):
            amount = 4.5 * M * q.months
        r = _rng("lines", p.get("account_id"), p.get("month"), p.get("company_id"), p.get("bucket"))
        n = 30 + r.randint(0, 120)
        amts = _amounts(n, amount or 1 * M, ("lines", p.get("account_id"), p.get("bucket"), p.get("month")))
        days = max(1, q.days)
        inst = self._sel(q) or INSTITUTES
        rows = []
        for i, a in enumerate(amts):
            d = date.fromordinal(q.df.toordinal() + r.randrange(days))
            if p.get("month"):
                d = date(int(p["month"][:4]), int(p["month"][5:]), 1 + r.randrange(28))
            co = inst[r.randrange(len(inst))][1]
            rows.append({"_id": 70000 + i, "date": d.isoformat(), "entry": f"{['BNK1', 'STF', 'MISC', 'BILL'][i % 4]}/2026/{1000 + i:05d}",
                         "account": p.get("account") or p.get("bucket") or "", "partner": DONORS[i % len(DONORS)] if i % 3 == 0 else _person(i),
                         "label": ["Monthly donation", "Fee receipt", "Utility bill", "Salary accrual", "Zakat transfer"][i % 5],
                         "company": co, "debit": a if i % 2 else 0, "credit": 0 if i % 2 else a, "balance": a})
        rows.sort(key=lambda x: x["date"], reverse=True)
        title = p.get("account") or p.get("bucket") or "Journal items"
        if p.get("month"):
            title += f" · {p['month']}"
        return title, [{"key": "date", "label": "Date", "type": "date"}, {"key": "entry", "label": "Entry"},
                       {"key": "partner", "label": "Partner"}, {"key": "label", "label": "Label"},
                       {"key": "company", "label": "Institute"},
                       {"key": "debit", "label": "Debit", "type": "money"},
                       {"key": "credit", "label": "Credit", "type": "money"},
                       {"key": "balance", "label": "Amount", "type": "money"}], rows, "balance"

    def _drill_students(self, p, q):
        rows_s = self.strength(q)["institutes"]
        inst = {r["id"]: r for r in rows_s}
        if p.get("institute_id"):
            pick = [inst[int(p["institute_id"])]] if int(p["institute_id"]) in inst else []
            title = f"Students · {pick[0]['institute']}" if pick else "Students"
        elif p.get("region"):
            pick = [r for r in rows_s if r["region"] == p["region"]]
            title = f"Students · {p['region']}"
        else:
            pick, title = rows_s, "Students"
        n_cap = None
        if p.get("trade_id"):
            title = f"Students · {p.get('course', 'course')}"
            n_cap = next((c["enrolled"] for c in self.strength(q)["by_course"] if c["trade_id"] == int(p["trade_id"])), 0)
        if p.get("slab") not in (None, ""):
            s = self.fees(q)["slabs"][int(p["slab"])]
            title, n_cap = f"Students with dues {s['slab']}", s["students"]
        rows, i = [], 0
        for r in pick:
            for _ in range(r["enrolled"]):
                rows.append({"_id": 100000 + i, "_drill": {"kind": "invoices", "params": {"student_id": 100000 + i,
                                                                                          "student": _person(i)}},
                             "name": _person(i), "gr_no": f"GR-{r['id']:02d}-{i:05d}", "institute": r["institute"],
                             "batch": f"Batch {2026 - i % 2}-{1 + i % 3}", "course": COURSES[i % len(COURSES)],
                             "shift": ["Morning", "Evening"][i % 2]})
                i += 1
        if p.get("trade_id"):
            rows = [x for x in rows if x["course"] == p.get("course")] or rows
        if n_cap is not None:
            rows = rows[::max(1, len(rows) // max(1, n_cap))][:n_cap]
        return title, [{"key": "name", "label": "Student"}, {"key": "gr_no", "label": "GR no."},
                       {"key": "institute", "label": "Institute"}, {"key": "batch", "label": "Batch"},
                       {"key": "course", "label": "Course"}, {"key": "shift", "label": "Shift"}], rows, None

    def _drill_invoices(self, p, q):
        f = self.fees(q)
        if p.get("student_id"):
            n, pend, title = 4, 12000.0, f"Invoices · {p.get('student', 'student')}"
        elif p.get("institute_id"):
            r = next((r for r in f["by_institute"] if r["institute_id"] == int(p["institute_id"])), None)
            n, pend, title = 180, (r or {}).get("pending", 0), f"Fee invoices · {(r or {}).get('name', '')}"
        elif p.get("trade_id"):
            r = next((r for r in f["by_course"] if r["trade_id"] == int(p["trade_id"])), None)
            n, pend, title = 150, (r or {}).get("pending", 0), f"Fee invoices · {(r or {}).get('name', '')}"
        else:
            n, pend, title = 400, f["totals"]["pending"], "Student invoices"
        if p.get("pending") in ("1", "true", True):
            title += " (unpaid)"
        amts = _amounts(n, pend, ("inv", p.get("student_id"), p.get("institute_id"), p.get("trade_id")))
        r = _rng("inv", title)
        rows = []
        for i, a in enumerate(amts):
            d = date.fromordinal(q.df.toordinal() + r.randrange(max(1, q.days)))
            tot = a + r.choice([0, 0, 5000, 10000])
            rows.append({"_id": 200000 + i, "number": f"STF/2026/{i + 1:05d}", "date": d.isoformat(),
                         "due": date.fromordinal(d.toordinal() + 10).isoformat(),
                         "student": p.get("student") or _person(i + 3), "company": "THF",
                         "total": tot, "pending": a, "status": "partial" if tot > a else "not_paid"})
        return title, [{"key": "number", "label": "Invoice"}, {"key": "date", "label": "Date", "type": "date"},
                       {"key": "due", "label": "Due", "type": "date"}, {"key": "student", "label": "Student"},
                       {"key": "total", "label": "Total", "type": "money"},
                       {"key": "pending", "label": "Pending", "type": "money"},
                       {"key": "status", "label": "Status", "type": "status"}], rows, "pending"

    def _drill_donations(self, p, q):
        inc = self.income(q)
        if p.get("partner_id"):
            d = next((d for d in inc["top_donors"] if d["partner_id"] == int(p["partner_id"])), None)
            amount, n, title = (d or {}).get("amount", 1 * M), (d or {}).get("gifts", 3), f"Donations · {p.get('donor', '')}"
        elif p.get("category"):
            fs = [f for f in inc["funds"] if f["category"] == p["category"] and (not p.get("scope") or f["scope"] == p["scope"])]
            amount, n, title = sum(f["amount"] for f in fs), 60, f"Donations · {p['category']}"
        elif p.get("support_type"):
            t = next((t for t in inc["support_types"] if t["type"] == p["support_type"]), None)
            amount, n, title = (t or {}).get("amount", 0), min(300, (t or {}).get("gifts", 10)), f"Donations · {p['support_type']}"
        else:
            amount, n, title = inc["funds_national"] + inc["funds_international"], 300, "Donations"
        amts = _amounts(n, amount, ("don", title))
        r = _rng("don", title)
        rows = []
        for i, a in enumerate(amts):
            d = date.fromordinal(q.df.toordinal() + r.randrange(max(1, q.days)))
            donor = p.get("donor") or (DONORS[i % len(DONORS)] if i % 2 else _person(i + 5))
            t = p.get("support_type") or ["donation", "zakat", "sponsorship"][i % 3]
            rows.append({"_id": 300000 + i, "order": f"S{40000 + i}", "date": d.isoformat(), "donor": donor,
                         "type": t, "receipt": f"{ {'donation': 'DN', 'zakat': 'ZK', 'sponsorship': 'SP'}.get(t, 'GR')}-{i + 1:05d}",
                         "company": "THF Head Office", "amount": a})
        rows.sort(key=lambda x: x["date"], reverse=True)
        return title, [{"key": "order", "label": "Order"}, {"key": "date", "label": "Date", "type": "date"},
                       {"key": "donor", "label": "Donor"}, {"key": "type", "label": "Type", "type": "status"},
                       {"key": "receipt", "label": "Receipt"}, {"key": "amount", "label": "Amount", "type": "money"}], rows, "amount"

    def _drill_orders(self, p, q):
        pur = self.purchases(q)
        v = next((v for v in pur["vendors"] if p.get("partner_id") and v["partner_id"] == int(p["partner_id"])), None)
        amount, n = (v["amount"], v["orders"]) if v else (pur["total"], 200)
        title = f"Purchase orders · {v['vendor']}" if v else "Purchase orders"
        amts = _amounts(n, amount, ("po", title))
        r = _rng("po", title)
        rows = [{"_id": 400000 + i, "order": f"P{10000 + i:05d}",
                 "date": date.fromordinal(q.df.toordinal() + r.randrange(max(1, q.days))).isoformat(),
                 "vendor": v["vendor"] if v else VENDORS[i % len(VENDORS)][0],
                 "company": INSTITUTES[i % len(INSTITUTES)][1], "billing": ["invoiced", "to invoice"][i % 4 == 0],
                 "amount": a} for i, a in enumerate(amts)]
        rows.sort(key=lambda x: x["date"], reverse=True)
        return title, [{"key": "order", "label": "PO"}, {"key": "date", "label": "Approved", "type": "date"},
                       {"key": "vendor", "label": "Vendor"}, {"key": "company", "label": "Company"},
                       {"key": "billing", "label": "Billing", "type": "status"},
                       {"key": "amount", "label": "Amount", "type": "money"}], rows, "amount"

    def _drill_approvals(self, p, q):
        it = next((i for i in self.approvals()["items"] if i["model"] == p.get("model") and i["state"] == p.get("state")
                   and (not p.get("move_type") or i["move_type"] == p.get("move_type"))), None)
        if not it:
            raise ValueError("Unknown approval queue")
        amts = _amounts(it["count"], it["amount"], ("ap", it["label"])) if it["amount"] else [None] * it["count"]
        rows = [{"_id": 500000 + i, "ref": f"{it['model'].split('.')[0].upper()[:4]}/{2026}/{i + 1:04d}",
                 "date": date(2026, 10, 1 + i % 28).isoformat(), "partner": VENDORS[i % len(VENDORS)][0],
                 "company": INSTITUTES[i % len(INSTITUTES)][1], "by": _person(i + 9), "waiting_days": 2 + (i * 5) % 23,
                 "amount": a} for i, a in enumerate(amts)]
        rows.sort(key=lambda x: -x["waiting_days"])
        return it["label"], [{"key": "ref", "label": "Reference"}, {"key": "date", "label": "Date", "type": "date"},
                             {"key": "partner", "label": "Partner"}, {"key": "company", "label": "Company"},
                             {"key": "by", "label": "Created by"},
                             {"key": "waiting_days", "label": "Days since change", "type": "int"},
                             {"key": "amount", "label": "Amount", "type": "money"}], rows, "amount"

    def _drill_open_items(self, p, q):
        kind = p.get("aging_kind", "receivable")
        ag = self.aging(q.dt, q.cids, kind)
        b = p.get("bucket")
        partners = ag["partners"]
        if p.get("partner_id"):
            partners = [x for x in partners if x["partner_id"] == int(p["partner_id"])]
        rows, i = [], 0
        for x in partners:
            for k, amt in enumerate(x["buckets"]):
                if b not in (None, "") and k != int(b):
                    continue
                for part in _amounts(2 + k % 3, amt, (kind, x["partner"], k)):
                    days = [0, 15, 45, 75, 130][k] + i % 12
                    rows.append({"_id": 600000 + i, "entry": f"{'STF' if kind == 'receivable' else 'BILL'}/2026/{i + 1:05d}",
                                 "partner": x["partner"], "company": INSTITUTES[i % len(INSTITUTES)][1],
                                 "due": date.fromordinal(q.dt.toordinal() - days).isoformat(), "days": days if k else 0,
                                 "amount": part})
                    i += 1
        rows.sort(key=lambda r: -r["days"])
        label = ("Receivables" if kind == "receivable" else "Payables") + (f" · {AGING_LABELS[int(b)]}" if b not in (None, "") else "")
        return label, [{"key": "entry", "label": "Entry"}, {"key": "partner", "label": "Partner"},
                       {"key": "company", "label": "Company"}, {"key": "due", "label": "Due", "type": "date"},
                       {"key": "days", "label": "Days overdue", "type": "int"},
                       {"key": "amount", "label": "Open amount", "type": "money"}], rows, "amount"
