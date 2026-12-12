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


class DemoProvider:
    mode = "demo"

    def meta(self) -> dict:
        return {
            "mode": self.mode,
            "default_period": {"date_from": "2026-07-01", "date_to": "2026-10-31"},
            "institutes": [{"id": i[0], "name": i[1], "region": i[2]} for i in INSTITUTES],
        }

    # -- students ----------------------------------------------------------------------
    def strength(self, date_from: date, date_to: date) -> dict:
        rows = _strength_rows()
        fees = {r["name"]: r for r in _fee_rows_by_institute()}
        for r in rows:
            f = fees[r["institute"]]
            r["collected"], r["pending"] = f["collected"], f["pending"]
        regions = {}
        for r in rows:
            g = regions.setdefault(r["region"], {"region": r["region"], "institutes": 0, "seats": 0,
                                                 "enrolled": 0, "collected": 0, "pending": 0})
            g["institutes"] += 1
            for k in ("seats", "enrolled", "collected", "pending"):
                g[k] += r[k]
        return {"institutes": rows, "regions": list(regions.values()), "notes": []}

    # -- fees --------------------------------------------------------------------------
    def fees(self, date_from: date, date_to: date) -> dict:
        by_inst = _with_recovery(_fee_rows_by_institute())
        by_course = _with_recovery(_fee_rows_by_course())
        slabs = [{"slab": s, "students": n, "amount": a} for s, n, a in SLABS]
        collected = sum(r["collected"] for r in by_inst)
        pending = sum(r["pending"] for r in by_inst)
        return {
            "by_institute": by_inst,
            "by_course": by_course,
            "slabs": slabs,
            "totals": {
                "collected": collected, "pending": pending,
                "recovery": collected / (collected + pending),
                "students_with_dues": sum(s["students"] for s in slabs),
                "billed_students": 5818,
            },
            "notes": [],
        }

    # -- income ------------------------------------------------------------------------
    def income(self, date_from: date, date_to: date) -> dict:
        rows = [{"source": s, "institutes": a, "head_office": b} for s, a, b in INCOME_SOURCES]
        funds = [{"category": c, "amount": a, "scope": s} for c, a, s in FUNDS]
        return {
            "sources": rows,
            "total": sum(r["institutes"] + r["head_office"] for r in rows),
            "head_office_total": sum(r["head_office"] for r in rows),
            "funds": funds,
            "funds_national": sum(f["amount"] for f in funds if f["scope"] == "national"),
            "funds_international": sum(f["amount"] for f in funds if f["scope"] == "international"),
            "notes": [],
        }

    def monthly(self, date_from: date, date_to: date) -> dict:
        return {"months": [{"month": m, "income": i, "expenses": e} for m, i, e in MONTHLY], "notes": []}

    def institute_net(self, date_from: date, date_to: date) -> dict:
        rows = []
        exp_total = MONTHLY[-1][2]
        w = [_W[i] for i in range(len(INSTITUTES))]
        exps = _spread(exp_total * 0.7, w)
        for k, (iid, name, _, _) in enumerate(INSTITUTES):
            net = INSTITUTE_NET_OCT[k % 4]
            rows.append({"id": iid, "institute": name, "income": exps[k] + net, "expenses": exps[k]})
        return {"institutes": rows, "notes": []}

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
    def expenses(self, date_from: date, date_to: date) -> dict:
        rows = [{"category": c, "amount": a, "salary": s} for c, a, s in EXPENSES]
        total = sum(r["amount"] for r in rows)
        salaries = sum(r["amount"] for r in rows if r["salary"])
        months = 4
        enrolled = sum(v[1] for v in REGION_TOTALS.values())
        return {"categories": rows, "total": total, "salaries": salaries,
                "cost_per_student_month": total / enrolled / months, "notes": []}

    def purchases(self, date_from: date, date_to: date) -> dict:
        rows = [{"vendor": v, "orders": n, "amount": a} for v, n, a in VENDORS]
        return {"vendors": rows, "total": sum(r["amount"] for r in rows),
                "vendor_count": len(rows), "notes": []}

    # -- balance sheet ------------------------------------------------------------------
    def balance(self, as_of: date) -> dict:
        assets = [{"line": n, "amount": a} for n, a in ASSETS]
        liabs = [{"line": n, "amount": a} for n, a in LIABILITIES]
        ta, tl = sum(a["amount"] for a in assets), sum(l["amount"] for l in liabs)
        free_cash = 380.0 * M + 215.0 * M - 124.0 * M
        monthly_exp = sum(e for _, _, e in MONTHLY) / len(MONTHLY)
        return {"assets": assets, "liabilities": liabs, "total_assets": ta, "total_liabilities": tl,
                "net_assets": ta - tl, "free_cash": free_cash,
                "runway_months": free_cash / monthly_exp, "notes": []}

    def staff(self) -> dict:
        return {"total": 459, "head_office": 79, "notes": []}

    def passouts(self) -> dict:
        return {"total": 55000, "notes": []}
