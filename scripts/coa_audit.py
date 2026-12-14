"""Read-only audit of the chart of accounts, per company, before any cleanup.

Answers, without changing anything in Odoo:
  * which companies exist and how they are related (parent / branch),
  * which accounts came with the default chart template (have an `account.*` XML id)
    and which were imported later (no XML id or an `__import__` / `__export__` one),
  * for every imported account: does it have journal items, is it used by a journal,
    tax, product category or partner (receivable / payable property)?
  * partner-level receivable / payable accounts that are set per contact.

Writes CSV files to ./coa_audit_out/ (override with an argument) and prints a summary.

Usage (from the repo root, with .env pointing at STAGING first):
    python scripts/coa_audit.py [out_dir]
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.odoo_client import OdooReadOnlyClient  # noqa: E402
from app.settings import get_settings  # noqa: E402


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def m2o(v):
    return v[0] if v else False


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "coa_audit_out")
    out.mkdir(parents=True, exist_ok=True)
    s = get_settings()
    c = OdooReadOnlyClient(s.odoo_url, s.odoo_db, s.odoo_login, s.odoo_api_key)
    company_ids = c.enable_all_companies()
    ctx = {"active_test": False, "allowed_company_ids": company_ids}

    companies = c.search_read("res.company", [], ["name", "parent_id", "chart_template"],
                              context=ctx)
    comp_name = {r["id"]: r["name"] for r in companies}
    write_csv(out / "companies.csv", [
        {"id": r["id"], "name": r["name"], "parent": (r["parent_id"] or [0, ""])[1],
         "chart_template": r.get("chart_template") or ""} for r in companies])

    accounts = c.search_read(
        "account.account", [],
        ["code", "name", "account_type", "company_id", "deprecated", "reconcile",
         "tag_ids", "create_date", "create_uid"], context=ctx)

    xmlids = c.search_read("ir.model.data", [("model", "=", "account.account")],
                           ["module", "name", "res_id"], context=ctx)
    xmlid_of = {x["res_id"]: f'{x["module"]}.{x["name"]}' for x in xmlids}

    usage = defaultdict(int)
    for g in c.read_group("account.move.line", [], ["account_id"], ["account_id"],
                          lazy=False, context=ctx):
        if g.get("account_id"):
            usage[g["account_id"][0]] = g["__count"]
    posted = defaultdict(int)
    for g in c.read_group("account.move.line", [("parent_state", "=", "posted")],
                          ["account_id"], ["account_id"], lazy=False, context=ctx):
        if g.get("account_id"):
            posted[g["account_id"][0]] = g["__count"]

    # Accounts referenced as defaults somewhere (would block or break on delete).
    refs = defaultdict(list)
    for j in c.search_read("account.journal", [],
                           ["name", "default_account_id", "suspense_account_id",
                            "profit_account_id", "loss_account_id"], context=ctx):
        for f in ("default_account_id", "suspense_account_id", "profit_account_id",
                  "loss_account_id"):
            if j.get(f):
                refs[j[f][0]].append(f"journal:{j['name']}")
    for t in c.search_read("account.tax.repartition.line", [("account_id", "!=", False)],
                           ["account_id", "tax_id"], context=ctx):
        refs[t["account_id"][0]].append(f"tax:{(t['tax_id'] or [0, ''])[1]}")
    props = c.search_read(
        "ir.property", [("value_reference", "=like", "account.account,%")],
        ["name", "res_id", "value_reference", "company_id"], context=ctx)
    partner_props = []
    for p in props:
        acc_id = int(p["value_reference"].split(",")[1])
        target = p["res_id"] or "DEFAULT"
        refs[acc_id].append(f"property:{p['name']}:{target}")
        if p["res_id"] and p["res_id"].startswith("res.partner,"):
            partner_props.append({"field": p["name"], "partner": p["res_id"],
                                  "account_id": acc_id,
                                  "company": (p["company_id"] or [0, ""])[1]})

    rows = []
    for a in accounts:
        xid = xmlid_of.get(a["id"], "")
        origin = ("template" if xid.startswith("account.")
                  else "imported" if (not xid or xid.startswith(("__import__", "__export__")))
                  else f"module:{xid.split('.')[0]}")
        n_lines = usage.get(a["id"], 0)
        if origin == "template":
            action = "KEEP (default)"
        elif n_lines:
            action = "KEEP/ARCHIVE (has journal items - cannot delete)"
        elif refs.get(a["id"]):
            action = "REVIEW (used as default somewhere)"
        else:
            action = "CAN DELETE"
        rows.append({
            "id": a["id"], "code": a["code"], "name": a["name"],
            "type": a["account_type"], "company": comp_name.get(m2o(a["company_id"]), ""),
            "origin": origin, "xmlid": xid, "journal_items": n_lines,
            "posted_items": posted.get(a["id"], 0), "used_by": "; ".join(refs.get(a["id"], [])),
            "deprecated": a["deprecated"], "created": a["create_date"],
            "created_by": (a["create_uid"] or [0, ""])[1], "proposed_action": action,
        })
    rows.sort(key=lambda r: (r["company"], r["code"]))
    write_csv(out / "accounts.csv", rows)
    write_csv(out / "partner_account_properties.csv", partner_props)

    print(f"Companies: {len(companies)}")
    for r in companies:
        print(f"  [{r['id']}] {r['name']}  parent={(r['parent_id'] or [0, '-'])[1]}")
    summary = defaultdict(lambda: defaultdict(int))
    for r in rows:
        summary[r["company"]][r["proposed_action"]] += 1
    print("\nAccounts by company and proposed action:")
    for comp, acts in sorted(summary.items()):
        print(f"  {comp}: " + ", ".join(f"{k}={v}" for k, v in sorted(acts.items())))
    print(f"\nPartner-specific receivable/payable settings: {len(partner_props)}")
    print(f"CSV files written to {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
