"""Check the read-only Odoo connection and that the models the dashboard needs exist.

Usage (from the repo root, with .env filled in):
    python scripts/check_odoo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.odoo_client import OdooError, OdooReadOnlyClient  # noqa: E402
from app.settings import get_settings  # noqa: E402

NEEDED = {
    "res.company": ["name", "city", "parent_id"],
    "op.region.line": ["region_id", "institute_id"],
    "op.student": ["institute_id", "batch_id", "trade"],
    "op.batch": ["start_date", "end_date"],
    "sitting.capacity": ["sitting_capacity", "institute", "batch"],
    "sms.graduation.record": ["overall_status"],
    "account.move": ["student_id", "amount_total", "amount_residual", "invoice_date"],
    "account.move.line": ["balance", "parent_state", "account_id", "company_id", "date"],
    "account.account": ["code", "account_type"],
    "sale.order": ["x_support_type", "amount_total", "date_order"],
    "res.partner": ["country_code", "is_company", "category_id"],
    "purchase.order": ["amount_total", "date_approve", "state"],
    "hr.employee": ["company_id"],
    "crossovered.budget.lines": ["planned_amount", "practical_amount", "general_budget_id"],
    "purchase.request": ["state"],
}


def main() -> int:
    s = get_settings()
    c = OdooReadOnlyClient(s.odoo_url, s.odoo_db, s.odoo_login, s.odoo_api_key)
    print(f"Connected as uid {c.uid}; companies: {c.enable_all_companies()}")
    ok = True
    for model, fields in NEEDED.items():
        try:
            have = c.fields_get(model)
            missing = [f for f in fields if f not in have]
            n = c.search_count(model, [])
            status = "OK" if not missing else f"MISSING FIELDS {missing}"
            ok &= not missing
            print(f"{model:28} {n:>8} records  {status}")
        except OdooError as e:
            ok = False
            print(f"{model:28} ERROR {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
