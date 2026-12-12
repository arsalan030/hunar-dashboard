"""LiveProvider against a fake Odoo that answers like Odoo 17 read_group / search_read."""
from datetime import date

import pytest

from app.live import LiveProvider
from app.mapping import Mapping
from app.settings import ROOT

HO = 1


class FakeOdoo:
    def __init__(self):
        self.calls = []

    def enable_all_companies(self):
        return [1, 2, 3]

    def search_read(self, model, domain, fields, **kw):
        self.calls.append(("search_read", model))
        if model == "res.company":
            return [{"id": 1, "name": "THF Head Office", "city": "Karachi", "parent_id": False},
                    {"id": 2, "name": "THF-AMTI", "city": "Karachi", "parent_id": [1, "HO"]},
                    {"id": 3, "name": "THF-FAASTI", "city": "Lahore", "parent_id": [1, "HO"]}]
        if model == "op.region.line":
            return [{"region_id": [1, "Sindh"], "institute_id": [2, "THF-AMTI"]},
                    {"region_id": [2, "Punjab"], "institute_id": [3, "THF-FAASTI"]}]
        if model == "account.account":
            accts = {10: ("410010001", "Donations", "income"), 11: ("41007", "Bank profit", "income_other"),
                     12: ("499999", "Misc income", "income"), 20: ("510001", "Salaries", "expense"),
                     30: ("100100", "Bank", "asset_cash"), 31: ("200100", "Payables", "liability_payable")}
            ids = domain[0][2]
            return [{"id": i, "code": accts[i][0], "name": accts[i][1], "account_type": accts[i][2]} for i in ids]
        if model == "op.student":
            return [{"id": 100, "institute_id": [2, "THF-AMTI"], "trade": [5, "CIT"]},
                    {"id": 101, "institute_id": [3, "THF-FAASTI"], "trade": [6, "Solar Technician"]}]
        if model == "res.partner":
            return [{"id": 50, "country_code": "PK", "is_company": True, "category_id": []},
                    {"id": 51, "country_code": "GB", "is_company": False, "category_id": [9]}]
        if model == "res.partner.category":
            return [{"id": 9, "name": "Overseas"}]
        return []

    def read_group(self, model, domain, fields, groupby, lazy=False, **kw):
        self.calls.append(("read_group", model, tuple(groupby)))
        types = next((d[2] for d in domain if isinstance(d, tuple) and d[0] == "account_id.account_type"), None)
        if model == "account.move.line":
            income = "income" in (types or [])
            if groupby == ["account_id", "company_id"]:
                return [{"account_id": [10, "Donations"], "company_id": [1, "HO"], "balance": -900.0, "__count": 1},
                        {"account_id": [10, "Donations"], "company_id": [2, "AMTI"], "balance": -300.0, "__count": 1},
                        {"account_id": [12, "Misc"], "company_id": [3, "FAASTI"], "balance": -50.0, "__count": 1}]
            if groupby == ["account_id"]:
                if types and "asset_cash" in types:
                    return [{"account_id": [30, "Bank"], "balance": 5000.0, "__count": 1},
                            {"account_id": [31, "Payables"], "balance": -1200.0, "__count": 1}]
                if income:
                    return [{"account_id": [12, "Misc"], "balance": -50.0, "__count": 1}]
                return [{"account_id": [20, "Salaries"], "balance": 700.0, "__count": 1}]
            if groupby == ["date:month"]:
                bal = -1000.0 if income else 600.0
                return [{"date:month": "July 2026", "__range": {"date:month": {"from": "2026-07-01", "to": "2026-08-01"}},
                         "balance": bal, "__count": 2}]
            if groupby == ["company_id"]:
                return [{"company_id": [2, "AMTI"], "balance": -400.0 if income else 250.0, "__count": 1}]
        if model == "account.move":
            return [{"student_id": [100, "A"], "amount_total": 20000.0, "amount_residual": 5000.0, "__count": 2},
                    {"student_id": [101, "B"], "amount_total": 30000.0, "amount_residual": 0.0, "__count": 1}]
        if model == "op.student":
            return [{"institute_id": [2, "AMTI"], "__count": 40}, {"institute_id": [3, "FAASTI"], "__count": 10}]
        if model == "sitting.capacity":
            return [{"institute": [2, "AMTI"], "sitting_capacity": 50.0, "__count": 1}]
        if model == "sale.order":
            return [{"partner_id": [50, "Corp"], "amount_total": 1000.0, "__count": 1},
                    {"partner_id": [51, "Abroad"], "amount_total": 400.0, "__count": 1}]
        if model == "purchase.order":
            return [{"partner_id": [70, "Vendor A"], "amount_total": 800.0, "__count": 3},
                    {"partner_id": [71, "Vendor B"], "amount_total": 200.0, "__count": 1}]
        if model == "hr.employee":
            return [{"company_id": [1, "HO"], "__count": 5}, {"company_id": [2, "AMTI"], "__count": 20}]
        return []

    def search_count(self, model, domain, **kw):
        return 12


@pytest.fixture
def live():
    return LiveProvider(FakeOdoo(), Mapping.load(ROOT / "config/mapping.yaml"), HO)


P = (date(2026, 7, 1), date(2026, 10, 31))


def test_institutes_exclude_head_office_and_use_regions(live):
    s = live.strength(*P)
    assert [r["institute"] for r in s["institutes"]] == ["THF-AMTI", "THF-FAASTI"]
    assert {r["region"] for r in s["regions"]} == {"Sindh", "Punjab"}
    amti = s["institutes"][0]
    assert (amti["seats"], amti["enrolled"]) == (50, 40)


def test_fees_collected_pending_and_slabs(live):
    f = live.fees(*P)
    assert f["totals"]["collected"] == 45000
    assert f["totals"]["pending"] == 5000
    assert f["totals"]["students_with_dues"] == 1
    assert f["slabs"][0]["students"] == 1  # 5,000 falls in 0-10,000
    assert {r["name"] for r in f["by_course"]} == {"CIT", "Solar Technician"}


def test_income_buckets_head_office_split_and_unmapped(live):
    i = live.income(*P)
    don = next(r for r in i["sources"] if r["source"] == "Donations")
    assert (don["institutes"], don["head_office"]) == (300, 900)
    other = next(r for r in i["sources"] if r["source"] == "Other income")
    assert other["institutes"] == 50
    assert any("not mapped" in n for n in i["notes"])
    assert i["funds_international"] == 400 and i["funds_national"] == 1000
    assert {f["category"] for f in i["funds"]} == {"Corporate donors", "Overseas Pakistanis"}


def test_monthly_signs(live):
    m = live.monthly(date(2026, 7, 1), date(2026, 7, 31))["months"]
    assert m == [{"month": "2026-07", "income": 1000.0, "expenses": 600.0}]


def test_purchases_and_staff(live):
    p = live.purchases(*P)
    assert p["vendors"][0] == {"vendor": "Vendor A", "orders": 3, "amount": 800.0}
    assert live.staff() == {"total": 25, "head_office": 5, "notes": []}


def test_balance_sheet_falls_back_to_account_types(live):
    b = live.balance(date(2026, 10, 31))
    assert {"line": "Bank & cash", "amount": 5000.0} in b["assets"]
    assert {"line": "Vendor payables", "amount": 1200.0} in b["liabilities"]
    assert b["net_assets"] == 3800.0


def test_passouts_baseline_plus_odoo(live):
    assert live.passouts()["recorded_in_odoo"] == 12
