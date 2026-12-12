"""Profile the live Odoo data (read-only) to help fill config/mapping.yaml.

Writes a Markdown report with: companies, chart of accounts with posted balances
for the last fiscal year, journals, partner tags, donation support types and
record counts. Nothing is written to Odoo.

Usage (from the repo root, with .env filled in):
    python scripts/profile_odoo.py [--from 2025-07-01] [--to 2026-06-30] [--out profile.md]
"""
import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.mapping import Mapping  # noqa: E402
from app.odoo_client import OdooError, OdooReadOnlyClient  # noqa: E402
from app.settings import get_settings  # noqa: E402


def main() -> int:
    today = date.today()
    fy = today.year if today.month >= 7 else today.year - 1
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="df", default=f"{fy - 1}-07-01")
    ap.add_argument("--to", dest="dt", default=f"{fy}-06-30")
    ap.add_argument("--out", default="odoo_profile.md")
    a = ap.parse_args()
    s = get_settings()
    c = OdooReadOnlyClient(s.odoo_url, s.odoo_db, s.odoo_login, s.odoo_api_key)
    c.enable_all_companies()
    m = Mapping.load(s.mapping_file)
    out = [f"# Odoo data profile\n\n{s.odoo_url} · db {s.odoo_db} · period {a.df} to {a.dt}\n"]

    out.append("## Companies\n\n| id | name | city |\n|---|---|---|")
    for r in c.search_read("res.company", [], ["name", "city"]):
        out.append(f"| {r['id']} | {r['name']} | {r.get('city') or ''} |")

    out.append("\n## Accounts with posted activity\n\nBucket = what config/mapping.yaml assigns today.\n")
    out.append("| code | name | type | balance | bucket |\n|---|---|---|---:|---|")
    groups = c.read_group("account.move.line", [("parent_state", "=", "posted"), ("date", ">=", a.df), ("date", "<=", a.dt)],
                          ["balance:sum"], ["account_id"])
    ids = [g["account_id"][0] for g in groups if g.get("account_id")]
    accs = {x["id"]: x for x in c.search_read("account.account", [("id", "in", ids)], ["code", "name", "account_type"],
                                              context={"active_test": False})}
    rows = []
    for g in groups:
        acc = accs.get(g["account_id"][0]) if g.get("account_id") else None
        if not acc:
            continue
        t = acc["account_type"]
        if t.startswith("income"):
            b = m.income_bucket(acc["code"]) or "UNMAPPED income"
        elif t.startswith("expense"):
            b = m.expense_bucket(acc["code"]) or "UNMAPPED expense"
        else:
            b = ""
        rows.append((acc["code"], acc["name"], t, g["balance"] or 0, b))
    for r in sorted(rows):
        out.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]:,.0f} | {r[4]} |")

    out.append("\n## Journals\n\n| code | name | type | company |\n|---|---|---|---|")
    for j in c.search_read("account.journal", [], ["code", "name", "type", "company_id"]):
        out.append(f"| {j['code']} | {j['name']} | {j['type']} | {j['company_id'][1] if j.get('company_id') else ''} |")

    out.append("\n## Partner tags (donor categories)\n\n| tag | partners |\n|---|---:|")
    try:
        for g in c.read_group("res.partner", [("category_id", "!=", False)], ["category_id"], ["category_id"]):
            out.append(f"| {g['category_id'][1]} | {g['__count']} |")
    except OdooError as e:
        out.append(f"(unavailable: {e})")

    out.append("\n## Donation support types\n\n| type | orders | amount |\n|---|---:|---:|")
    try:
        for g in c.read_group("sale.order", [("x_support_type", "!=", False), ("state", "in", ["sale", "done"])],
                              ["amount_total:sum"], ["x_support_type"]):
            out.append(f"| {g['x_support_type']} | {g['__count']} | {g['amount_total'] or 0:,.0f} |")
    except OdooError as e:
        out.append(f"(unavailable: {e})")

    out.append("\n## Record counts\n\n| model | records |\n|---|---:|")
    for model in ["op.student", "op.batch", "sitting.capacity", "sms.graduation.record", "account.move",
                  "sale.order", "purchase.order", "purchase.request", "hr.employee", "crossovered.budget.lines"]:
        try:
            out.append(f"| {model} | {c.search_count(model, []):,} |")
        except OdooError as e:
            out.append(f"| {model} | unavailable ({str(e)[:60]}) |")

    Path(a.out).write_text("\n".join(out) + "\n")
    print(f"Wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
