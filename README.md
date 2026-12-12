# THF Management Dashboard

A web dashboard for The Hunar Foundation's management team. It runs on its own server and **only reads** from the production Odoo 17 instance on Odoo.sh. It never creates, changes or deletes anything there.

The pages follow the deck *Hunar Foundation Management Dashboard (Draft 29-10-2026)*:

| Page | Deck slides | Main Odoo source |
| --- | --- | --- |
| At a glance | 1–2 | all of the below |
| Strength & fees | 3–6 | `op.student`, `sitting.capacity`, student invoices (`account.move.student_id`) |
| Income & funds | 7–8 | posted `account.move.line` (income accounts), donation `sale.order` + donor partners |
| Income vs expenses | 9–11 | posted `account.move.line` by month and company |
| Expenses & purchases | 12–13 | expense accounts, confirmed `purchase.order` |
| Assets & liabilities | 14 | balance-sheet accounts as of the end date |

Institutes are Odoo companies (`res.company`), and Head Office is the company set in `HEAD_OFFICE_COMPANY_ID`.

## What the dashboard shows

- **Filters on every page:** period presets (fiscal year to date, last fiscal year, quarter, month, last 12 months, custom), an institute picker grouped by region (plus Head Office), and a compare-to-previous-period toggle. Filters live in the URL, so a view can be bookmarked or shared.
- **Overview (CEO view):** KPI tiles with change vs the previous period and target status, monthly income vs spend, a "Needs attention" list (recovery below target, empty seats, deficits, over-budget lines, overdue receivables, approvals waiting, low cash runway) and a sortable institutes table.
- **Students & fees, Fundraising & income, Spending & purchases, Institutes.**
- **Accounting:** profit and loss by account vs the previous period, balance sheet, cash and bank (in/out by month, balances by account), receivables and payables aging, budget vs actual (Odoo budgets).
- **Action items:** approval queues (bills, payments, salary approvals, POs, purchase requests), overdue receivables, over-budget lines, institutes below the recovery target.
- **Data check:** income and expense accounts not yet mapped in `config/mapping.yaml`.
- **Click-through everywhere:** tiles, bars, months, table rows and cells open a records drawer with search, paging, CSV download and an "Open in Odoo" link per record. Rows such as accounts drill further into journal items.
- **Settings (gear icon):** targets, alert thresholds, which overview tiles show, light/dark theme, compact or full rupee amounts. Saved per browser; organisation defaults are in `config/dashboard.yaml`.

To fill the mapping from real data, run `python scripts/profile_odoo.py` (read-only). It writes a Markdown report of the chart of accounts with balances and current bucket, journals, partner tags, donation types and record counts.

## Read-only by design

- `backend/app/odoo_client.py` sends only `search_read`, `read_group`, `read`, `search`, `search_count`, `fields_get` and `name_search`. Any other method raises `WriteBlockedError` before a request is made, and a test checks this.
- Use a dedicated Odoo user with read-only rights and an API key. Never use an admin account.
- Only posted journal entries and confirmed orders are counted. Entries still in THF's approval states are left out.
- Results are cached (`CACHE_TTL_SECONDS`, default 15 minutes) to keep load off production.

## Run it locally (demo data)

```bash
pip install -r backend/requirements.txt
cp .env.example .env          # DATA_MODE=demo by default
cd backend && uvicorn app.main:app --reload
# open http://localhost:8000
```

Demo mode shows the deck's sample figures with a "Demo data" badge, so the layout can be reviewed before Odoo access exists.

## Connect to Odoo (live, read-only)

1. In Odoo, create an internal user, for example "Dashboard API", with **read-only** access to Accounting, Sales, Purchase, Employees and OpenEduCat / SMS. Give it access to **all companies**.
2. Log in as that user, then go to *Preferences → Account Security → New API Key* and copy the key.
3. Fill in `.env`:
   ```
   DATA_MODE=live
   ODOO_URL=https://thehunarfoundation.odoo.com
   ODOO_DB=<database name from Odoo.sh>
   ODOO_LOGIN=<the API user's login>
   ODOO_API_KEY=<the key>
   HEAD_OFFICE_COMPANY_ID=<res.company id of Head Office>
   ```
4. Check the connection and models: `python scripts/check_odoo.py`
5. **Restart uvicorn** after any change to `.env`. Settings are read once at startup and
   `--reload` only watches `.py` files, so an already running server keeps showing demo data.
   The first log lines show which mode was loaded, e.g.
   `THF dashboard: DATA_MODE=live, .env loaded from .../hunar-dashboard/.env`.
5. Start the app and open `/api/mapping/unmapped` to see which income and expense accounts still need mapping.

## Account and donor mapping

`config/mapping.yaml` decides which accounts belong to each income source, expense category and balance-sheet line (by account code prefix), and how donors are classified (by partner tag and country). Finance can edit it without code changes. Lines marked `TODO` still need codes from the live chart of accounts. Until they're filled in, those amounts appear under "Other income" or "Other expenses", and the app shows a note saying so.

## Deploy on a separate server

```bash
git clone https://github.com/arsalan030/hunar-dashboard && cd hunar-dashboard
cp .env.example .env   # fill in live settings, and DASHBOARD_USER / DASHBOARD_PASSWORD
docker compose up -d --build
```

Put it behind HTTPS (for example Nginx or Caddy as a reverse proxy) and set `DASHBOARD_USER` / `DASHBOARD_PASSWORD` to turn on login. The server needs outbound HTTPS to `thehunarfoundation.odoo.com` and nothing else.

## Tests

```bash
cd backend && python -m pytest -q
```

They cover the write block, every KPI calculation against a fake Odoo, and every API endpoint in demo mode.

## Known gaps (need a decision, not code)

- **Donor type (slide 8):** donors need partner tags (Corporate, Individual, Zakat, Government, TEVTA, Overseas, Foundation, CSR) and a country.
- **Donor pledges (slide 14):** Odoo has no pledge model.
- **Pass-outs:** the historical total before Odoo is a fixed baseline in `mapping.yaml`.
- **Fees pending:** counted as the unpaid balance of posted student invoices dated in the period.
