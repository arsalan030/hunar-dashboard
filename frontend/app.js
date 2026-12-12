/* THF Management Dashboard: pages, filters, drill-down drawer and settings. */
(function () {
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => [...(r || document).querySelectorAll(s)];

  // ---------------------------------------------------------------- state
  const LS = "thf-dashboard-settings-v2";
  const state = {
    meta: null, config: {}, page: "overview",
    f: { preset: null, df: null, dt: null, cids: [], compare: true },
    settings: {}, notes: new Set(), redraw: [],
  };
  const DEFAULT_SETTINGS = () => ({
    theme: "light", numbers: "compact", hidden: [],
    targets: { fill_rate: 0.85, recovery: 0.85, salaries_share: 0.55, runway_months: 12, surplus_margin: 0.05,
               ...(state.config.targets || {}) },
    alerts: { approval_waiting_days: 7, overdue_share: 0.3, ...(state.config.alerts || {}) },
  });

  // ---------------------------------------------------------------- formatting
  const CR = 1e7, MN = 1e6;
  function rs(v) {
    if (v == null || isNaN(v)) return "–";
    if (state.settings.numbers === "full") return "Rs " + Math.round(v).toLocaleString("en-PK");
    const a = Math.abs(v);
    if (a >= CR) return `Rs ${(v / CR).toFixed(2)} Cr`;
    if (a >= 1e5) return `Rs ${(v / MN).toFixed(1)} M`;
    return "Rs " + Math.round(v).toLocaleString("en-PK");
  }
  const rsFull = (v) => (v == null || isNaN(v) ? "–" : Math.round(v).toLocaleString("en-PK"));
  const rsAxis = (v) => {
    const a = Math.abs(v);
    if (a >= CR) return `${(v / CR).toFixed(a >= 10 * CR ? 0 : 1)} Cr`;
    if (a >= MN) return `${(v / MN).toFixed(0)} M`;
    if (a >= 1e3) return `${(v / 1e3).toFixed(0)} k`;
    return String(Math.round(v));
  };
  const num = (v) => (v == null || isNaN(v) ? "–" : Math.round(v).toLocaleString("en-PK"));
  const pct = (v, d = 0) => (v == null || isNaN(v) ? "–" : `${(v * 100).toFixed(d)}%`);
  const monthLabel = (m) => new Date(m + "-01T00:00:00").toLocaleString("en-GB", { month: "short", year: "2-digit" });
  const dlabel = (d) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const sum = (a, k) => a.reduce((s, r) => s + (+(typeof k === "function" ? k(r) : r[k]) || 0), 0);

  function deltaHtml(cmp, goodWhen, isRatio) {
    if (!state.f.compare || !cmp || cmp.previous == null) return "";
    let ch = cmp.change;
    let txt;
    if (isRatio) {
      const cur = cmp.previous + (cmp.change != null ? cmp.change * Math.abs(cmp.previous) : 0);
      const pts = (cur - cmp.previous) * 100;
      txt = `${pts >= 0 ? "▲" : "▼"} ${Math.abs(pts).toFixed(1)} pts`;
      ch = pts;
    } else {
      if (ch == null) return "";
      txt = `${ch >= 0 ? "▲" : "▼"} ${Math.abs(ch * 100).toFixed(1)}%`;
    }
    const flat = Math.abs(ch) < 0.005;
    const good = goodWhen === "up" ? ch > 0 : ch < 0;
    return `<span class="delta ${flat ? "flat" : good ? "good" : "bad"}" title="Previous period: ${esc(isRatio ? pct(cmp.previous, 1) : rs(cmp.previous))}">${txt} vs prev.</span>`;
  }

  function statusHtml(level, text) {
    return `<span class="status ${level}">${esc(text)}</span>`;
  }
  const level = (v, target, higherIsBetter = true) => {
    if (v == null || target == null) return null;
    const ok = higherIsBetter ? v >= target : v <= target;
    const near = higherIsBetter ? v >= target * 0.9 : v <= target * 1.1;
    return ok ? "good" : near ? "warn" : "bad";
  };

  // ---------------------------------------------------------------- api
  function filterParams() {
    const p = { date_from: state.f.df, date_to: state.f.dt };
    if (state.f.cids.length) p.company_ids = state.f.cids.join(",");
    return p;
  }
  async function api(path, extra) {
    const p = new URLSearchParams({ ...filterParams(), ...(extra || {}) });
    const r = await fetch(`/api/${path}${path.includes("?") ? "&" : "?"}${p}`, { credentials: "same-origin" });
    if (!r.ok) throw new Error(`${path}: ${r.status} ${(await r.text()).slice(0, 300)}`);
    const data = await r.json();
    (data.notes || []).forEach((n) => state.notes.add(n));
    return data;
  }

  // ---------------------------------------------------------------- periods
  function presets() {
    const fy = state.meta.fiscal_year_start_month || 7;
    const today = new Date();
    const d = (y, m, day) => new Date(y, m - 1, day);
    const fyStartYear = today.getMonth() + 1 >= fy ? today.getFullYear() : today.getFullYear() - 1;
    const fyStart = d(fyStartYear, fy, 1);
    const qIdx = Math.floor(((today.getMonth() + 1 - fy + 12) % 12) / 3);
    const qStart = new Date(fyStart.getFullYear(), fyStart.getMonth() + 3 * qIdx, 1);
    const prevQStart = new Date(qStart.getFullYear(), qStart.getMonth() - 3, 1);
    const mStart = d(today.getFullYear(), today.getMonth() + 1, 1);
    const prevMStart = new Date(today.getFullYear(), today.getMonth() - 1, 1);
    const end = (s, months) => new Date(s.getFullYear(), s.getMonth() + months, 0);
    const list = [];
    const dp = state.meta.default_period;
    if (state.meta.mode === "demo") list.push(["deck", "Deck period (Jul–Oct 2026)", dp.date_from, dp.date_to]);
    list.push(
      ["fytd", "This fiscal year to date", iso(fyStart), iso(today)],
      ["lfy", "Last fiscal year", iso(d(fyStartYear - 1, fy, 1)), iso(end(d(fyStartYear - 1, fy, 1), 12))],
      ["qtd", "This quarter to date", iso(qStart), iso(today)],
      ["lq", "Last quarter", iso(prevQStart), iso(end(prevQStart, 3))],
      ["mtd", "This month to date", iso(mStart), iso(today)],
      ["lm", "Last month", iso(prevMStart), iso(end(prevMStart, 1))],
      ["l12", "Last 12 months", iso(new Date(today.getFullYear(), today.getMonth() - 11, 1)), iso(today)],
      ["custom", "Custom dates…", null, null],
    );
    return list;
  }

  function applyPreset(id) {
    const p = presets().find((x) => x[0] === id);
    state.f.preset = id;
    if (p && p[2]) { state.f.df = p[2]; state.f.dt = p[3]; }
    $("#custom").hidden = id !== "custom";
    $("#df").value = state.f.df; $("#dt").value = state.f.dt;
  }

  function syncUrl() {
    const u = new URLSearchParams();
    u.set("p", state.f.preset);
    if (state.f.preset === "custom") { u.set("df", state.f.df); u.set("dt", state.f.dt); }
    if (state.f.cids.length) u.set("c", state.f.cids.join(","));
    if (!state.f.compare) u.set("cmp", "0");
    history.replaceState(null, "", `?${u}${location.hash}`);
  }

  function readUrl() {
    const u = new URLSearchParams(location.search);
    const list = presets();
    const def = state.meta.mode === "demo" ? "deck" : "fytd";
    const p = list.some((x) => x[0] === u.get("p")) ? u.get("p") : def;
    applyPreset(p);
    if (p === "custom" && u.get("df") && u.get("dt")) { state.f.df = u.get("df"); state.f.dt = u.get("dt"); $("#df").value = state.f.df; $("#dt").value = state.f.dt; }
    state.f.cids = (u.get("c") || "").split(",").map(Number).filter(Boolean);
    state.f.compare = u.get("cmp") !== "0";
  }

  // ---------------------------------------------------------------- institute picker
  function allCompanies() {
    const ho = state.meta.head_office;
    return [...state.meta.institutes, ...(ho ? [{ id: ho.id, name: ho.name, region: "Head Office" }] : [])];
  }
  function pickerLabel() {
    const n = state.f.cids.length;
    if (!n) return "All institutes + Head Office";
    if (n === 1) return (allCompanies().find((c) => c.id === state.f.cids[0]) || {}).name || "1 selected";
    return `${n} selected`;
  }
  function buildPicker() {
    const panel = $("#picker-panel");
    const groups = {};
    allCompanies().forEach((c) => (groups[c.region] = groups[c.region] || []).push(c));
    const sel = new Set(state.f.cids);
    panel.innerHTML = `<div class="acts"><button data-a="all">All</button><button data-a="inst">Institutes only</button><button data-a="ho">Head Office only</button><button class="primary" data-a="apply">Apply</button></div>` +
      Object.entries(groups).map(([g, cs]) => `<label class="row grp"><input type="checkbox" data-region="${esc(g)}"> ${esc(g)} <span class="muted small">(${cs.length})</span></label>` +
        cs.map((c) => `<label class="row"><input type="checkbox" data-id="${c.id}" ${sel.has(c.id) ? "checked" : ""}> ${esc(c.name)}</label>`).join("")).join("");
    const refreshGroups = () => $$("input[data-region]", panel).forEach((g) => {
      const boxes = $$("input[data-id]", panel).filter((b) => groups[g.dataset.region].some((c) => String(c.id) === b.dataset.id));
      g.checked = boxes.every((b) => b.checked); g.indeterminate = !g.checked && boxes.some((b) => b.checked);
    });
    refreshGroups();
    panel.onchange = (e) => {
      if (e.target.dataset.region) {
        const ids = groups[e.target.dataset.region].map((c) => String(c.id));
        $$("input[data-id]", panel).forEach((b) => { if (ids.includes(b.dataset.id)) b.checked = e.target.checked; });
      }
      refreshGroups();
    };
    panel.onclick = (e) => {
      const a = e.target.dataset && e.target.dataset.a;
      if (!a) return;
      const ho = state.meta.head_office && state.meta.head_office.id;
      if (a === "all") $$("input[data-id]", panel).forEach((b) => (b.checked = false));
      if (a === "inst") $$("input[data-id]", panel).forEach((b) => (b.checked = +b.dataset.id !== ho));
      if (a === "ho") $$("input[data-id]", panel).forEach((b) => (b.checked = +b.dataset.id === ho));
      refreshGroups();
      if (a === "apply" || a === "all") {
        const ids = $$("input[data-id]:checked", panel).map((b) => +b.dataset.id);
        state.f.cids = ids.length === allCompanies().length ? [] : ids;
        closePicker();
        onFilterChange();
      }
    };
  }
  function closePicker() { $("#picker-panel").hidden = true; $("#picker-btn").setAttribute("aria-expanded", "false"); }

  // ---------------------------------------------------------------- UI helpers
  const page = () => $("#page");
  function card(title, hint, body = "", id = "") {
    return `<section class="card" ${id ? `id="${id}"` : ""}><div class="card-head"><h2>${esc(title)}</h2>${hint ? `<span class="hint">${esc(hint)}</span>` : ""}</div>${body}</section>`;
  }
  function section(title, hint) {
    return `<div class="section"><h2>${esc(title)}</h2>${hint ? `<span class="muted small">${esc(hint)}</span>` : ""}</div>`;
  }
  function onDraw(fn) { state.redraw.push(fn); fn(); }

  /* Sortable table. cols: [{key,label,fmt,cls,left,click(row)}]; opts: rows, total(row obj), onRow(row) */
  function table(container, cols, rows, opts = {}) {
    let sortKey = opts.sortKey, dir = opts.dir || -1;
    function draw() {
      const data = [...rows];
      if (sortKey) data.sort((a, b) => {
        const x = a[sortKey], y = b[sortKey];
        if (typeof x === "number" || typeof y === "number") return ((x ?? -Infinity) - (y ?? -Infinity)) * dir;
        return String(x ?? "").localeCompare(String(y ?? "")) * dir;
      });
      container.innerHTML = `<div class="tbl-wrap"><table><thead><tr>${cols.map((c) => `<th class="sortable ${c.left ? "l" : ""}" data-k="${esc(c.key)}">${esc(c.label)}${sortKey === c.key ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead><tbody>` +
        data.map((r, i) => `<tr data-i="${i}" class="${opts.onRow ? "click" : ""} ${r._cls || ""}">${cols.map((c) => {
          const v = c.fmt ? c.fmt(r[c.key], r) : esc(r[c.key]);
          return `<td class="${c.left ? "l" : ""} ${c.click ? "click" : ""} ${c.cls ? c.cls(r) : ""}" data-c="${esc(c.key)}">${v}</td>`;
        }).join("")}</tr>`).join("") +
        (opts.total ? `<tr class="total">${cols.map((c) => `<td class="${c.left ? "l" : ""}">${opts.total[c.key] != null ? (c.fmt ? c.fmt(opts.total[c.key], opts.total) : esc(opts.total[c.key])) : ""}</td>`).join("")}</tr>` : "") +
        "</tbody></table></div>";
      $$("th.sortable", container).forEach((th) => th.addEventListener("click", () => {
        if (sortKey === th.dataset.k) dir = -dir; else { sortKey = th.dataset.k; dir = -1; }
        draw();
      }));
      $$("tbody tr[data-i]", container).forEach((tr) => tr.addEventListener("click", (e) => {
        const r = data[+tr.dataset.i];
        const td = e.target.closest("td");
        const col = cols.find((c) => c.key === (td && td.dataset.c));
        if (col && col.click) return col.click(r);
        if (opts.onRow) opts.onRow(r);
      }));
    }
    draw();
  }

  function tilesHtml(tiles) {
    const hidden = new Set(state.settings.hidden || []);
    return `<div class="tiles">${tiles.filter((t) => !hidden.has(t.id)).map((t) =>
      `<button class="tile" data-tile="${t.id}" title="${esc(t.title || "Click to open the records behind this number")}">
        <span class="label">${esc(t.label)}</span>
        <span class="row"><span class="value">${esc(t.value)}</span><span class="spark" data-spark="${t.id}"></span></span>
        <span class="sub">${t.sub || ""}</span>
        ${t.delta || t.status ? `<span class="sub">${t.delta || ""} ${t.status || ""}</span>` : ""}
        <span class="go">↗</span></button>`).join("")}</div>`;
  }
  function bindTiles(tiles) {
    tiles.forEach((t) => {
      const b = $(`[data-tile="${t.id}"]`);
      if (b && t.click) b.addEventListener("click", t.click);
      const s = $(`[data-spark="${t.id}"]`);
      if (s && t.spark) Charts.spark(s, t.spark, t.sparkColor);
    });
  }

  function notesHtml() {
    if (!state.notes.size) return "";
    return `<details class="notes"><summary>How these numbers are calculated (${state.notes.size})</summary><ul>${[...state.notes].map((n) => `<li>${esc(n)}</li>`).join("")}</ul></details>`;
  }

  // ---------------------------------------------------------------- drill drawer
  const drawer = { stack: [] };
  function drill(kind, params, title) {
    drawer.stack = [{ kind, params: params || {}, title: title || "Records", offset: 0, search: "" }];
    openDrawer();
  }
  function drillPush(kind, params, title) {
    drawer.stack.push({ kind, params: params || {}, title: title || "Records", offset: 0, search: "" });
    loadDrawer();
  }
  function openDrawer() {
    $("#scrim").hidden = false;
    $("#drawer").classList.add("open");
    $("#drawer").setAttribute("aria-hidden", "false");
    loadDrawer();
  }
  function closeDrawer() {
    $("#scrim").hidden = true;
    $("#drawer").classList.remove("open");
    $("#drawer").setAttribute("aria-hidden", "true");
  }
  const LIMIT = 50;
  async function drillFetch(lvl, offset, limit) {
    const p = { ...lvl.params, offset, limit };
    if (lvl.search) p.search = lvl.search;
    Object.keys(p).forEach((k) => (p[k] == null || p[k] === "") && delete p[k]);
    return api(`drill/${lvl.kind}`, p);
  }
  async function loadDrawer() {
    const lvl = drawer.stack[drawer.stack.length - 1];
    $("#drawer-search").value = lvl.search;
    $("#crumbs").innerHTML = drawer.stack.map((l, i) => i === drawer.stack.length - 1
      ? `<span>${esc(l.title)}</span>` : `<button data-i="${i}">${esc(l.title)}</button><span class="sep">›</span>`).join("");
    $$("#crumbs button").forEach((b) => b.addEventListener("click", () => { drawer.stack = drawer.stack.slice(0, +b.dataset.i + 1); loadDrawer(); }));
    $("#drawer-body").innerHTML = '<div class="skeleton"></div>';
    $("#drawer-sum").textContent = "";
    try {
      const d = await drillFetch(lvl, lvl.offset, LIMIT);
      lvl.data = d;
      if (d.title && drawer.stack.length === 1 && lvl.title === "Records") lvl.title = d.title;
      $("#crumbs").lastElementChild.textContent = lvl.title === "Records" ? d.title : lvl.title;
      renderDrawer(lvl, d);
    } catch (e) {
      $("#drawer-body").innerHTML = `<div class="error">${esc(e.message)}</div>`;
    }
  }
  function cellFmt(col, v) {
    if (v == null || v === "") return "";
    if (col.type === "money") return `<span class="${v < 0 ? "neg" : ""}">${rsFull(v)}</span>`;
    if (col.type === "int") return num(v);
    if (col.type === "date") return esc(v);
    if (col.type === "status") return `<span class="pill">${esc(String(v).replace(/_/g, " "))}</span>`;
    return esc(v);
  }
  function renderDrawer(lvl, d) {
    const from = d.total_count ? lvl.offset + 1 : 0, to = lvl.offset + d.rows.length;
    $("#drawer-sum").innerHTML = `${num(d.total_count)} records` + (d.sum != null ? ` · ${esc(d.sum_label || "Total")} <b>Rs ${rsFull(d.sum)}</b>` : "") +
      (d.demo ? ' · <span class="pill">demo records</span>' : "") +
      (d.rows.some((r) => r._drill) ? ' · <span class="muted">click a row to open its detail</span>' : "");
    const cols = d.columns;
    $("#drawer-body").innerHTML = d.rows.length ? `<table><thead><tr>${cols.map((c) => `<th class="${c.type === "money" || c.type === "int" ? "" : "l"}">${esc(c.label)}</th>`).join("")}<th></th></tr></thead><tbody>` +
      d.rows.map((r, i) => `<tr data-i="${i}" class="${r._drill ? "click" : ""}">${cols.map((c) => `<td class="${c.type === "money" || c.type === "int" ? "" : "l"}">${cellFmt(c, r[c.key])}</td>`).join("")}<td>${r._link ? `<a class="odoo-link" href="${esc(r._link)}" target="_blank" rel="noopener">Open in Odoo ↗</a>` : r._drill ? "›" : ""}</td></tr>`).join("") +
      "</tbody></table>" : '<div class="empty">No records match.</div>';
    $$("#drawer-body tr[data-i]").forEach((tr) => tr.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      const r = d.rows[+tr.dataset.i];
      if (r._drill) drillPush(r._drill.kind, r._drill.params, r[cols[0].key] && cols[0].key !== "date" ? String(r[cols[0].key]) + (r[cols[1].key] && cols[0].key === "code" ? " " + r[cols[1].key] : "") : "Detail");
    }));
    $("#drawer-foot").innerHTML = `<span class="muted">${num(from)}–${num(to)} of ${num(d.total_count)}</span>
      <span><button id="pg-prev" ${lvl.offset ? "" : "disabled"}>‹ Previous</button> <button id="pg-next" ${to < d.total_count ? "" : "disabled"}>Next ›</button></span>`;
    $("#pg-prev").onclick = () => { lvl.offset = Math.max(0, lvl.offset - LIMIT); loadDrawer(); };
    $("#pg-next").onclick = () => { lvl.offset += LIMIT; loadDrawer(); };
  }
  async function drawerCsv() {
    const lvl = drawer.stack[drawer.stack.length - 1];
    if (!lvl || !lvl.data) return;
    const btn = $("#drawer-csv");
    btn.disabled = true; btn.textContent = "Preparing…";
    try {
      const rows = [];
      let off = 0, total = Infinity, cols = lvl.data.columns;
      while (off < total && off < 20000) {
        const d = await drillFetch(lvl, off, 500);
        cols = d.columns; total = d.total_count;
        rows.push(...d.rows);
        if (!d.rows.length) break;
        off += d.rows.length;
      }
      const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
      const csv = [cols.map((c) => q(c.label)).concat(q("Odoo link")).join(",")]
        .concat(rows.map((r) => cols.map((c) => q(r[c.key])).concat(q(r._link || "")).join(","))).join("\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = `${(lvl.data.title || lvl.kind).replace(/[^\w-]+/g, "_")}_${state.f.df}_${state.f.dt}.csv`;
      a.click();
      URL.revokeObjectURL(a.href);
    } finally {
      btn.disabled = false; btn.textContent = "Download CSV";
    }
  }

  // ---------------------------------------------------------------- pages
  const pages = {};
  const instName = (id) => (allCompanies().find((c) => c.id === id) || {}).name || id;

  pages.overview = async () => {
    const [o, m, s, f, net, appr, bud, ar] = await Promise.all([
      api("overview"), api("monthly"), api("strength"), api("fees"), api("institute-net"), api("approvals"), api("budget"), api("aging", { kind: "receivable" }),
    ]);
    const t = state.settings.targets;
    const months = m.months;
    const funds = o.funds_raised;
    const tiles = [
      { id: "enrolled", label: "Students enrolled", value: num(o.enrolled), sub: `${num(o.seats)} seats · ${pct(o.fill_rate)} filled`,
        delta: deltaHtml(o.compare.enrolled, "up"), status: statusHtml(level(o.fill_rate, t.fill_rate) || "good", `target ${pct(t.fill_rate)}`),
        click: () => drill("students", {}, "Students enrolled") },
      { id: "income", label: "Total income", value: rs(o.income), sub: "donations, zakat, fees, profit", delta: deltaHtml(o.compare.income, "up"),
        spark: months.map((x) => x.income), click: () => go("accounting") },
      { id: "expenses", label: "Total spend", value: rs(o.expenses), sub: `salaries ${pct(o.salaries_share)} of spend`, delta: deltaHtml(o.compare.expenses, "down"),
        spark: months.map((x) => x.expenses), sparkColor: "--series-2", click: () => go("spending") },
      { id: "surplus", label: "Net surplus", value: rs(o.surplus), sub: `margin ${pct(o.surplus_margin, 1)}`, delta: deltaHtml(o.compare.surplus, "up"),
        status: statusHtml(level(o.surplus_margin, t.surplus_margin) || "bad", `target ${pct(t.surplus_margin)}`),
        spark: months.map((x) => x.income - x.expenses), click: () => go("accounting") },
      { id: "funds", label: "Funds raised", value: rs(funds), sub: "donor gifts in the period",
        delta: deltaHtml(o.compare.funds_raised, "up"), click: () => drill("donations", {}, "Donations") },
      { id: "collected", label: "Fees collected", value: rs(o.fees_collected), sub: `recovery ${pct(o.recovery)}`, delta: deltaHtml(o.compare.fees_collected, "up"),
        status: statusHtml(level(o.recovery, t.recovery) || "good", `target ${pct(t.recovery)}`), click: () => go("students") },
      { id: "pending", label: "Fees pending", value: rs(o.fees_pending), sub: `${num(f.totals.students_with_dues)} students with dues`, delta: deltaHtml(o.compare.fees_pending, "down"),
        click: () => drill("invoices", { pending: 1 }, "Unpaid student invoices") },
      { id: "cash", label: "Free cash", value: rs(o.free_cash), sub: `runway ${o.runway_months == null ? "–" : o.runway_months.toFixed(1) + " months"}`,
        status: statusHtml(level(o.runway_months, t.runway_months) || "bad", `target ${t.runway_months} mo`),
        click: () => drill("accounts", { bucket_type: "cash", bucket: "Bank & cash" }, "Bank & cash") },
      { id: "net_assets", label: "Net assets", value: rs(o.net_assets), sub: "assets minus liabilities", click: () => go("accounting", "balance") },
      { id: "approvals", label: "Waiting for approval", value: num(o.approvals_waiting), sub: "bills, payments, POs, requests",
        status: o.approvals_waiting ? statusHtml("warn", "needs action") : statusHtml("good", "clear"), click: () => go("actions") },
      { id: "institutes", label: "Institutes", value: num(o.institutes.total), sub: `${o.institutes.home} Karachi · ${o.institutes.outstation} outstation`, click: () => go("institutes") },
      { id: "staff", label: "Staff", value: num(o.staff.total), sub: `${num(o.staff.head_office)} at Head Office`, title: "Employees in Odoo HR" },
      { id: "passouts", label: "Pass-outs to date", value: num(o.passouts) + "+", sub: "graduates since founding", title: "Baseline + graduations recorded in Odoo" },
    ];

    // attention items
    const alerts = [];
    const instRows = s.institutes.map((r) => {
      const n = net.institutes.find((x) => x.id === r.id) || {};
      const billed = r.collected + r.pending;
      return { ...r, fill: r.seats ? r.enrolled / r.seats : null, recovery: billed ? r.collected / billed : null,
               income: n.income || 0, expenses: n.expenses || 0, net: (n.income || 0) - (n.expenses || 0) };
    });
    const lowRec = instRows.filter((r) => r.recovery != null && r.recovery < t.recovery).sort((a, b) => a.recovery - b.recovery);
    if (lowRec.length) alerts.push({ lvl: "bad", title: `${lowRec.length} institutes below the ${pct(t.recovery)} fee recovery target`,
      text: lowRec.slice(0, 3).map((r) => `${r.institute} ${pct(r.recovery)}`).join(" · "), go: () => drill("invoices", { institute_id: lowRec[0].id, pending: 1 }) });
    const lowFill = instRows.filter((r) => r.fill != null && r.fill < t.fill_rate * 0.9).sort((a, b) => a.fill - b.fill);
    if (lowFill.length) alerts.push({ lvl: "warn", title: `${lowFill.length} institutes have empty seats (fill below ${pct(t.fill_rate * 0.9)})`,
      text: lowFill.slice(0, 3).map((r) => `${r.institute} ${pct(r.fill)}`).join(" · "), go: () => go("students") });
    const deficit = instRows.filter((r) => r.net < 0);
    if (deficit.length) alerts.push({ lvl: "warn", title: `${deficit.length} institutes spent more than they earned`,
      text: deficit.slice(0, 3).map((r) => `${r.institute} ${rs(r.net)}`).join(" · "), go: () => go("institutes") });
    const over = (bud.lines || []).filter((l) => l.used != null && l.used > 1);
    if (over.length) alerts.push({ lvl: "bad", title: `${over.length} budget lines are over budget`,
      text: over.slice(0, 3).map((l) => `${l.line} ${pct(l.used)}`).join(" · "), go: () => go("accounting", "budget") });
    if (ar.total && ar.overdue / ar.total > state.settings.alerts.overdue_share) alerts.push({ lvl: "warn",
      title: `${pct(ar.overdue / ar.total)} of receivables are overdue (${rs(ar.overdue)})`,
      text: `${rs(ar.buckets[4].amount)} is more than 90 days late`, go: () => drill("open_items", { aging_kind: "receivable", bucket: 4 }, "Receivables over 90 days") });
    if (appr.total) alerts.push({ lvl: "warn", title: `${num(appr.total)} records waiting for approval`,
      text: appr.items.slice(0, 3).map((i) => `${i.label} (${i.count})`).join(" · "), go: () => go("actions") });
    if (o.runway_months != null && o.runway_months < t.runway_months) alerts.push({ lvl: "bad", title: `Cash runway is ${o.runway_months.toFixed(1)} months`,
      text: `Target is ${t.runway_months} months of spend`, go: () => go("accounting", "balance") });
    if (!alerts.length) alerts.push({ lvl: "good", title: "Nothing needs attention for this selection", text: "All targets are met.", go: () => {} });

    page().innerHTML = `<h1>Overview</h1><p class="lead">How the Foundation is doing for the selected period and institutes. Every number, bar and row opens the Odoo records behind it.</p>` +
      tilesHtml(tiles) +
      `<div class="grid g32" style="margin-top:14px">` +
      card("Income and spend by month", "click a month to see its entries", '<div id="c-monthly"></div>') +
      card("Needs attention", `${alerts.filter((a) => a.lvl !== "good").length} items`, `<div class="alerts">${alerts.map((a, i) =>
        `<button class="alert ${a.lvl}" data-a="${i}"><span class="ic">${a.lvl === "good" ? "✓" : "!"}</span><span><b>${esc(a.title)}</b><span>${esc(a.text)}</span></span></button>`).join("")}</div>`) +
      `</div>` + section("Institutes at a glance", "click a column header to sort, a row to open the institute") +
      `<section class="card" id="t-inst"></section>` + notesHtml();
    bindTiles(tiles);
    $$("[data-a]").forEach((b) => b.addEventListener("click", () => alerts[+b.dataset.a].go()));
    onDraw(() => Charts.lines($("#c-monthly"), {
      rows: months, x: "month", xLabel: (r) => monthLabel(r.month), fmt: rs, axisFmt: rsAxis, height: 250,
      series: [{ key: "income", name: "Income", colorVar: "--series-1" }, { key: "expenses", name: "Spend", colorVar: "--series-2" }],
      extraTip: (r) => `Net: ${rs(r.income - r.expenses)}`,
      onClick: (r) => drill("lines", { month: r.month, types: "income,income_other,expense,expense_depreciation,expense_direct_cost" }, `Income & spend · ${monthLabel(r.month)}`),
    }));
    table($("#t-inst"), [
      { key: "institute", label: "Institute", left: true },
      { key: "region", label: "Region", left: true },
      { key: "enrolled", label: "Enrolled", fmt: num, click: (r) => drill("students", { institute_id: r.id }, `Students · ${r.institute}`) },
      { key: "fill", label: "Seats filled", fmt: (v) => `${pct(v)} ${v != null ? statusHtml(level(v, t.fill_rate), "") : ""}` },
      { key: "recovery", label: "Fee recovery", fmt: (v) => `${pct(v)} ${v != null ? statusHtml(level(v, t.recovery), "") : ""}` },
      { key: "pending", label: "Fees pending", fmt: rs, click: (r) => drill("invoices", { institute_id: r.id, pending: 1 }, `Unpaid fees · ${r.institute}`) },
      { key: "income", label: "Income", fmt: rs, click: (r) => drill("lines", { company_id: r.id, types: "income,income_other" }, `Income · ${r.institute}`) },
      { key: "expenses", label: "Spend", fmt: rs, click: (r) => drill("lines", { company_id: r.id, types: "expense,expense_depreciation,expense_direct_cost" }, `Spend · ${r.institute}`) },
      { key: "net", label: "Net", fmt: (v) => `<span class="${v < 0 ? "neg" : ""}">${rs(v)}</span>` },
    ], instRows, { sortKey: "enrolled", onRow: (r) => go("institutes", String(r.id)),
      total: { institute: "Total", enrolled: sum(instRows, "enrolled"), pending: sum(instRows, "pending"), income: sum(instRows, "income"), expenses: sum(instRows, "expenses"), net: sum(instRows, "net"),
               fill: sum(instRows, "seats") ? sum(instRows, "enrolled") / sum(instRows, "seats") : null,
               recovery: (sum(instRows, "collected") + sum(instRows, "pending")) ? sum(instRows, "collected") / (sum(instRows, "collected") + sum(instRows, "pending")) : null } });
  };

  pages.students = async () => {
    const [s, f] = await Promise.all([api("strength"), api("fees")]);
    const t = state.settings.targets;
    const T = f.totals;
    const seats = sum(s.institutes, "seats"), enr = sum(s.institutes, "enrolled");
    const tiles = [
      { id: "s-seats", label: "Seats", value: num(seats), sub: `${s.institutes.length} institutes`, click: () => drill("students", {}, "Students") },
      { id: "s-enrolled", label: "Enrolled", value: num(enr), sub: `${pct(seats ? enr / seats : null)} of seats`, status: statusHtml(level(seats ? enr / seats : null, t.fill_rate) || "good", `target ${pct(t.fill_rate)}`), click: () => drill("students", {}, "Students") },
      { id: "s-collected", label: "Fees collected", value: rs(T.collected), sub: `${num(T.billed_students)} students billed`, click: () => drill("invoices", {}, "Student invoices") },
      { id: "s-pending", label: "Fees pending", value: rs(T.pending), sub: `${num(T.students_with_dues)} students with dues`, click: () => drill("invoices", { pending: 1 }, "Unpaid student invoices") },
      { id: "s-recovery", label: "Recovery", value: pct(T.recovery), sub: "collected ÷ billed", status: statusHtml(level(T.recovery, t.recovery) || "good", `target ${pct(t.recovery)}`) },
    ];
    page().innerHTML = `<h1>Students &amp; fees</h1><p class="lead">Seats, enrolment and fee recovery by region, institute and course. Click any bar to list the students or invoices.</p>` +
      tilesHtml(tiles) + section("By region") + '<section class="card" id="t-regions"></section>' +
      `<div class="grid g2" style="margin-top:14px">` +
      card("Seats filled by institute", "bar = enrolled, track = seats, tick = target", '<div id="c-seats"></div>') +
      card("Enrolled by course", "click a course for its students", '<div id="c-course"></div>') +
      card("Fees by institute", "click collected or pending", '<div id="c-fee-inst"></div>') +
      card("Fees by course", "click collected or pending", '<div id="c-fee-course"></div>') +
      `</div><div class="grid g2" style="margin-top:14px">` +
      card("Students with dues, by amount owed", "click a slab for the students", '<div id="c-slabs"></div>') +
      card("Lowest fee recovery", "institutes furthest from target", '<div id="t-low"></div>') + `</div>` + notesHtml();
    bindTiles(tiles);
    table($("#t-regions"), [
      { key: "region", label: "Region", left: true }, { key: "institutes", label: "Institutes", fmt: num },
      { key: "seats", label: "Seats", fmt: num }, { key: "enrolled", label: "Enrolled", fmt: num, click: (r) => drill("students", { region: r.region }, `Students · ${r.region}`) },
      { key: "fill", label: "Filled", fmt: (v) => pct(v) }, { key: "collected", label: "Collected", fmt: rs }, { key: "pending", label: "Pending", fmt: rs },
      { key: "recovery", label: "Recovery", fmt: (v) => `${pct(v)} ${statusHtml(level(v, t.recovery) || "good", "")}` },
    ], s.regions.map((r) => ({ ...r, fill: r.seats ? r.enrolled / r.seats : null, recovery: r.collected + r.pending ? r.collected / (r.collected + r.pending) : null })),
    { sortKey: "enrolled" });
    const byFill = [...s.institutes].sort((a, b) => b.enrolled / (b.seats || 1) - a.enrolled / (a.seats || 1));
    const instRows = f.by_institute.filter((r) => r.collected + r.pending > 0);
    onDraw(() => {
      Charts.hbar($("#c-seats"), { rows: byFill, label: "institute", fmt: num, track: { key: "seats", name: "Seats" }, target: t.fill_rate,
        series: [{ key: "enrolled", name: "Enrolled", colorVar: "--series-1" }], endLabel: (r) => `${num(r.enrolled)} / ${num(r.seats)}`,
        extraTip: (r) => `Filled: ${pct(r.seats ? r.enrolled / r.seats : null)}`, onClick: (r) => drill("students", { institute_id: r.id }, `Students · ${r.institute}`) });
      Charts.hbar($("#c-course"), { rows: s.by_course || [], label: "course", fmt: num, series: [{ key: "enrolled", name: "Enrolled", colorVar: "--series-1" }],
        onClick: (r) => drill("students", { trade_id: r.trade_id, course: r.course }, `Students · ${r.course}`) });
      Charts.hbar($("#c-fee-inst"), { rows: instRows, label: "name", fmt: rs,
        series: [{ key: "collected", name: "Collected", colorVar: "--series-1" }, { key: "pending", name: "Pending", colorVar: "--series-2" }],
        extraTip: (r) => `Recovery: ${pct(r.recovery)}`,
        onClick: (r, k) => drill("invoices", { institute_id: r.institute_id, pending: k === "pending" ? 1 : "" }, `${k === "pending" ? "Unpaid fees" : "Fee invoices"} · ${r.name}`) });
      Charts.hbar($("#c-fee-course"), { rows: f.by_course.filter((r) => r.collected + r.pending > 0), label: "name", fmt: rs,
        series: [{ key: "collected", name: "Collected", colorVar: "--series-1" }, { key: "pending", name: "Pending", colorVar: "--series-2" }],
        extraTip: (r) => `Recovery: ${pct(r.recovery)}`,
        onClick: (r, k) => drill("invoices", { trade_id: r.trade_id, course: r.name, pending: k === "pending" ? 1 : "" }, `${k === "pending" ? "Unpaid fees" : "Fee invoices"} · ${r.name}`) });
      Charts.columns($("#c-slabs"), { rows: f.slabs, label: "slab", fmt: num, xLabel: (r) => r.slab.replace(/(\d+),(\d{3})/g, (_, a) => `${a}k`).replace(/ /g, ""), axisFmt: num, height: 240,
        series: [{ key: "students", name: "Students", colorVar: "--series-2" }], extraTip: (r) => `Owed: ${rs(r.amount)}`,
        onClick: (r) => drill("students", { slab: r.index }, `Students with dues ${r.slab}`) });
    });
    table($("#t-low"), [
      { key: "name", label: "Institute", left: true }, { key: "pending", label: "Pending", fmt: rs },
      { key: "recovery", label: "Recovery", fmt: (v) => `${pct(v)} ${statusHtml(level(v, t.recovery) || "good", "")}` },
    ], [...instRows].sort((a, b) => (a.recovery ?? 1) - (b.recovery ?? 1)).slice(0, 8), { onRow: (r) => drill("invoices", { institute_id: r.institute_id, pending: 1 }, `Unpaid fees · ${r.name}`) });
  };

  pages.fundraising = async () => {
    const i = await api("income");
    const funds = i.funds_national + i.funds_international;
    const tiles = [
      { id: "f-income", label: "Total income", value: rs(i.total), sub: `${rs(i.head_office_total)} at Head Office`, click: () => go("accounting") },
      { id: "f-funds", label: "Funds raised", value: rs(funds), sub: `${num(i.donor_count)} donors`, click: () => drill("donations", {}, "Donations") },
      { id: "f-nat", label: "National", value: rs(i.funds_national), sub: `${pct(funds ? i.funds_national / funds : null)} of funds`, click: () => drill("donations", {}, "Donations") },
      { id: "f-int", label: "International", value: rs(i.funds_international), sub: `${pct(funds ? i.funds_international / funds : null)} of funds`, click: () => drill("donations", {}, "Donations") },
    ];
    page().innerHTML = `<h1>Fundraising &amp; income</h1><p class="lead">Where the money comes from: income by source (from the general ledger) and gifts by donor type (from donation orders).</p>` +
      tilesHtml(tiles) + `<div class="grid g2" style="margin-top:14px">` +
      card("Income by source", "click institutes or Head Office for the accounts", '<div id="c-src"></div>') +
      card("Funds raised by donor type", "click for the donations", '<div id="c-funds"></div>') +
      card("Gifts by support type", "donation, zakat, sponsorship…", '<div id="c-types"></div>') +
      card("Top donors", "click a donor for their gifts", '<div id="t-donors"></div>') + `</div>` + notesHtml();
    bindTiles(tiles);
    onDraw(() => {
      Charts.hbar($("#c-src"), { rows: i.sources, label: "source", fmt: rs,
        series: [{ key: "institutes", name: "Institutes", colorVar: "--series-1" }, { key: "head_office", name: "Head Office", colorVar: "--series-2" }],
        onClick: (r) => drill("accounts", { bucket_type: "income", bucket: r.source }, r.source) });
      const fr = [...new Set(i.funds.map((x) => x.category))].map((c) => ({ category: c,
        national: sum(i.funds.filter((x) => x.category === c && x.scope === "national"), "amount"),
        international: sum(i.funds.filter((x) => x.category === c && x.scope === "international"), "amount") }));
      Charts.hbar($("#c-funds"), { rows: fr.sort((a, b) => b.national + b.international - a.national - a.international), label: "category", fmt: rs,
        series: [{ key: "national", name: "National", colorVar: "--series-1" }, { key: "international", name: "International", colorVar: "--series-3" }],
        onClick: (r, k) => drill("donations", { category: r.category, scope: k || "" }, r.category) });
      Charts.hbar($("#c-types"), { rows: (i.support_types || []).map((x) => ({ ...x, label: String(x.type).replace(/_/g, " ") })), label: "label", fmt: rs,
        series: [{ key: "amount", name: "Amount", colorVar: "--series-1" }], extraTip: (r) => `Gifts: ${num(r.gifts)}`,
        onClick: (r) => drill("donations", { support_type: r.type }, `Donations · ${r.label}`) });
    });
    table($("#t-donors"), [{ key: "donor", label: "Donor", left: true }, { key: "gifts", label: "Gifts", fmt: num }, { key: "amount", label: "Amount", fmt: rs }],
      i.top_donors || [], { sortKey: "amount", onRow: (r) => drill("donations", { partner_id: r.partner_id, donor: r.donor }, r.donor) });
  };

  pages.accounting = async (sub) => {
    const [p, b, c, ar, ap, bud] = await Promise.all([api("pnl"), api("balance"), api("cash"), api("aging", { kind: "receivable" }), api("aging", { kind: "payable" }), api("budget")]);
    const inc = p.sections[0];
    const tiles = [
      { id: "a-income", label: "Income", value: rs(inc.current), delta: deltaHtml({ previous: inc.previous, change: inc.previous ? (inc.current - inc.previous) / Math.abs(inc.previous) : null }, "up"), click: () => drill("accounts", { bucket_type: "pnl", bucket: "Income" }, "Income accounts") },
      { id: "a-net", label: "Net surplus", value: rs(p.net.current), delta: deltaHtml({ previous: p.net.previous, change: p.net.previous ? (p.net.current - p.net.previous) / Math.abs(p.net.previous) : null }, "up") },
      { id: "a-cash", label: "Bank & cash", value: rs(c.closing), sub: `in ${rs(c.inflow)} · out ${rs(c.outflow)}`, click: () => drill("accounts", { bucket_type: "cash", bucket: "Bank & cash" }, "Bank & cash") },
      { id: "a-ar", label: "Receivables", value: rs(ar.total), sub: `${rs(ar.overdue)} overdue`, click: () => drill("open_items", { aging_kind: "receivable" }, "Receivables") },
      { id: "a-ap", label: "Payables", value: rs(ap.total), sub: `${rs(ap.overdue)} overdue`, click: () => drill("open_items", { aging_kind: "payable" }, "Payables") },
      { id: "a-na", label: "Net assets", value: rs(b.net_assets), sub: `as of ${dlabel(b.as_of)}` },
    ];
    page().innerHTML = `<h1>Accounting</h1><p class="lead">Posted entries only. Profit and loss compares with the previous period of the same length (${esc(dlabel(p.previous_period.date_from))} – ${esc(dlabel(p.previous_period.date_to))}). Click any account to list its journal items.</p>` +
      tilesHtml(tiles) + section("Profit and loss") + '<section class="card" id="t-pnl"></section>' +
      `<div id="balance"></div>` + section("Balance sheet", `as of ${dlabel(b.as_of)}`) + `<div class="grid g2">` +
      card("Assets", "click a line for its accounts", '<div id="t-assets"></div>') + card("Liabilities", "click a line for its accounts", '<div id="t-liabs"></div>') + `</div>` +
      section("Cash and bank") + `<div class="grid g32">` + card("Cash in and out by month", "click a month for the bank entries", '<div id="c-cash"></div>') +
      card("Balances by account", "", '<div id="t-cash"></div>') + `</div>` +
      section("Receivables and payables", "ages counted from the due date") + `<div class="grid g2">` +
      card("Receivables aging", "click a bucket or a partner", '<div id="c-ar"></div><div id="t-ar"></div>') +
      card("Payables aging", "click a bucket or a partner", '<div id="c-ap"></div><div id="t-ap"></div>') + `</div>` +
      `<div id="budget"></div>` + section("Budget vs actual") + card(bud.available ? `Used ${pct(bud.planned ? bud.actual / bud.planned : null)} of ${rs(bud.planned)}` : "Budgets", "bar = actual, track = budget", '<div id="c-budget"></div>') + notesHtml();
    bindTiles(tiles);

    // P&L statement with collapsible sections
    const open = new Set();
    const drawPnl = () => {
      const rows = [];
      p.sections.forEach((s) => {
        rows.push({ _cls: "section-row", _sec: s.section, name: `${open.has(s.section) ? "▾" : "▸"} ${s.section}`, current: s.current, previous: s.previous, change: s.current - s.previous });
        if (open.has(s.section)) s.accounts.forEach((a) => rows.push({ _cls: "sub", _acc: a, name: `${a.code} ${a.name}`, current: a.current, previous: a.previous, change: a.current - a.previous }));
      });
      rows.push({ _cls: "total", name: "Net surplus", current: p.net.current, previous: p.net.previous, change: p.net.current - p.net.previous });
      const el = $("#t-pnl");
      el.innerHTML = `<div class="tbl-wrap"><table><thead><tr><th>Account</th><th>${esc(dlabel(p.period.date_from))} – ${esc(dlabel(p.period.date_to))}</th><th>Previous period</th><th>Change</th><th>%</th></tr></thead><tbody>` +
        rows.map((r, i) => `<tr data-i="${i}" class="${r._cls} ${r._acc ? "click" : ""}"><td>${esc(r.name)}</td><td>${rs(r.current)}</td><td>${rs(r.previous)}</td><td class="${r.change < 0 ? "neg" : ""}">${rs(r.change)}</td><td>${r.previous ? pct((r.current - r.previous) / Math.abs(r.previous), 1) : "–"}</td></tr>`).join("") + "</tbody></table></div>";
      $$("tr[data-i]", el).forEach((tr) => tr.addEventListener("click", () => {
        const r = rows[+tr.dataset.i];
        if (r._sec) { open.has(r._sec) ? open.delete(r._sec) : open.add(r._sec); drawPnl(); }
        else if (r._acc) drill("lines", { account_id: r._acc.account_id, account: `${r._acc.code} ${r._acc.name}`, amount: r._acc.current }, `${r._acc.code} ${r._acc.name}`);
      }));
    };
    drawPnl();

    const bsTable = (sel, side, rows, total) => table($(sel), [{ key: "line", label: "Line", left: true }, { key: "amount", label: "Amount", fmt: rs }, { key: "share", label: "Share", fmt: (v) => pct(v) }],
      rows.map((r) => ({ ...r, share: total ? r.amount / total : null })), { sortKey: "amount", total: { line: "Total", amount: total },
        onRow: (r) => drill("accounts", { bucket_type: side, bucket: r.line }, r.line) });
    bsTable("#t-assets", "assets", b.assets, b.total_assets);
    bsTable("#t-liabs", "liabilities", b.liabilities, b.total_liabilities);
    table($("#t-cash"), [{ key: "name", label: "Account", left: true }, { key: "inflow", label: "In", fmt: rs }, { key: "outflow", label: "Out", fmt: rs }, { key: "closing", label: "Closing", fmt: rs }],
      c.accounts, { sortKey: "closing", total: { name: "Total", inflow: c.inflow, outflow: c.outflow, closing: c.closing },
        onRow: (r) => drill("lines", { account_id: r.account_id, account: `${r.code} ${r.name}`, amount: r.inflow }, r.name) });
    const agingTable = (sel, ag) => table($(sel), [{ key: "partner", label: "Partner", left: true }, { key: "b0", label: "Not due", fmt: rs }, { key: "b1", label: "1–30", fmt: rs }, { key: "b2", label: "31–60", fmt: rs }, { key: "b3", label: "61–90", fmt: rs }, { key: "b4", label: "90+", fmt: rs, cls: (r) => (r.b4 > 0 ? "neg" : "") }, { key: "total", label: "Total", fmt: rs }],
      ag.partners.map((x) => ({ ...x, b0: x.buckets[0], b1: x.buckets[1], b2: x.buckets[2], b3: x.buckets[3], b4: x.buckets[4] })).slice(0, 10),
      { sortKey: "total", onRow: (r) => drill("open_items", { aging_kind: ag.kind, partner_id: r.partner_id }, r.partner) });
    agingTable("#t-ar", ar); agingTable("#t-ap", ap);
    onDraw(() => {
      Charts.columns($("#c-cash"), { rows: c.months, label: "month", xLabel: (r) => monthLabel(r.month), fmt: rs, axisFmt: rsAxis, height: 240,
        series: [{ key: "inflow", name: "Cash in", colorVar: "--series-1" }, { key: "outflow", name: "Cash out", colorVar: "--series-2" }],
        onClick: (r) => drill("lines", { month: r.month, types: "asset_cash" }, `Bank & cash · ${monthLabel(r.month)}`) });
      const agingBars = (sel, ag) => Charts.hbar($(sel), { rows: ag.buckets.map((x, k) => ({ ...x, ["v" + k]: x.amount })), label: "bucket", fmt: rs, labelWidth: 110,
        series: ag.buckets.map((_, k) => ({ key: "v" + k, name: ag.buckets[k].bucket, colorVar: `--ord-${k + 1}` })), endLabel: (r) => `${rs(r.amount)} · ${num(r.items)}`,
        onClick: (r) => drill("open_items", { aging_kind: ag.kind, bucket: r.index }, `${ag.kind === "receivable" ? "Receivables" : "Payables"} · ${r.bucket}`) });
      $("#c-ar").innerHTML = ""; $("#c-ap").innerHTML = "";
      agingBars("#c-ar", ar); agingBars("#c-ap", ap);
      $$("#c-ar .legend, #c-ap .legend").forEach((l) => l.remove());
      if (bud.available) Charts.hbar($("#c-budget"), { rows: bud.lines, label: "line", fmt: rs, track: { key: "planned", name: "Budget" },
        series: [{ key: "actual", name: "Actual", colorVar: "--series-1" }], endLabel: (r) => `${pct(r.used)} of ${rs(r.planned)}`,
        onClick: (r) => drill("accounts", { bucket_type: "expense", bucket: r.line }, r.line) });
      else $("#c-budget").innerHTML = `<div class="empty">${esc((bud.notes || [])[0] || "No budgets in Odoo for this period.")}</div>`;
    });
    if (sub) setTimeout(() => { const el = $("#" + sub); if (el) el.scrollIntoView({ behavior: "smooth" }); }, 50);
  };

  pages.spending = async () => {
    const [e, pu, bud] = await Promise.all([api("expenses"), api("purchases"), api("budget")]);
    const t = state.settings.targets;
    const tiles = [
      { id: "e-total", label: "Total spend", value: rs(e.total), click: () => drill("accounts", { bucket_type: "pnl", bucket: "Operating expenses" }, "Operating expense accounts") },
      { id: "e-sal", label: "Salaries", value: rs(e.salaries), sub: `${pct(e.total ? e.salaries / e.total : null)} of spend`, status: statusHtml(level(e.total ? e.salaries / e.total : null, t.salaries_share, false) || "good", `target ≤ ${pct(t.salaries_share)}`) },
      { id: "e-cps", label: "Cost per student / month", value: rs(e.cost_per_student_month), sub: "spend ÷ enrolled ÷ months" },
      { id: "e-po", label: "Purchase orders", value: rs(pu.total), sub: `${num(pu.orders)} orders · ${num(pu.vendor_count)} vendors`, click: () => drill("orders", {}, "Purchase orders") },
      { id: "e-top5", label: "Top 5 vendors share", value: pct(pu.top5_share), sub: "concentration of purchasing" },
    ];
    page().innerHTML = `<h1>Spending &amp; purchases</h1><p class="lead">What the money is spent on, who it is paid to, and how spend compares with budget.</p>` + tilesHtml(tiles) +
      `<div class="grid g2" style="margin-top:14px">` + card("Spend by category", "click a category for its accounts", '<div id="c-exp"></div>') +
      card("Top vendors by purchase orders", "click a vendor for the orders", '<div id="c-vendors"></div>') + `</div>` +
      section("Budget vs actual") + card("By budget line", "bar = actual, track = budget", '<div id="c-bud2"></div>') + notesHtml();
    bindTiles(tiles);
    onDraw(() => {
      Charts.hbar($("#c-exp"), { rows: [...e.categories].sort((a, b) => b.amount - a.amount), label: "category", fmt: rs,
        series: [{ key: "amount", name: "Spend", colorVar: "--series-2" }], extraTip: (r) => `${pct(r.amount / e.total, 1)} of spend${r.salary ? " · salaries" : ""}`,
        endLabel: (r) => `${rs(r.amount)} · ${pct(r.amount / e.total)}`, onClick: (r) => drill("accounts", { bucket_type: "expense", bucket: r.category }, r.category) });
      Charts.hbar($("#c-vendors"), { rows: pu.vendors, label: "vendor", fmt: rs, series: [{ key: "amount", name: "Amount", colorVar: "--series-1" }],
        extraTip: (r) => `Orders: ${num(r.orders)}`, onClick: (r) => drill("orders", { partner_id: r.partner_id, vendor: r.vendor }, r.vendor) });
      if (bud.available) Charts.hbar($("#c-bud2"), { rows: bud.lines, label: "line", fmt: rs, track: { key: "planned", name: "Budget" },
        series: [{ key: "actual", name: "Actual", colorVar: "--series-1" }], endLabel: (r) => `${pct(r.used)} of ${rs(r.planned)}` });
      else $("#c-bud2").innerHTML = `<div class="empty">${esc((bud.notes || [])[0] || "No budgets in Odoo for this period.")}</div>`;
    });
  };

  pages.institutes = async (sub) => {
    const [net, s, f] = await Promise.all([api("institute-net"), api("strength"), api("fees")]);
    const ids = net.institutes.map((r) => r.id);
    let sel = +sub || ids[0];
    page().innerHTML = `<h1>Institutes</h1><p class="lead">Income and spend per institute for the period, and a 12-month trend for one institute. Head Office income and costs are shown separately and not allocated.</p>` +
      `<div class="grid g2">` + card("Income vs spend by institute", "click an institute to see its trend", '<div id="c-net"></div>') +
      card("Trend", "", `<label class="field">Institute <select id="inst-sel">${net.institutes.map((r) => `<option value="${r.id}" ${r.id === sel ? "selected" : ""}>${esc(r.institute)}</option>`).join("")}</select></label><div id="inst-kpis" style="margin:10px 0"></div><div id="c-trend"></div>`) + `</div>` +
      (net.head_office ? section("Head Office") + card(net.head_office.institute, "", `<div class="tiles"><div class="tile"><span class="label">Income</span><span class="value">${rs(net.head_office.income)}</span></div><div class="tile"><span class="label">Spend</span><span class="value">${rs(net.head_office.expenses)}</span></div><div class="tile"><span class="label">Net</span><span class="value">${rs(net.head_office.income - net.head_office.expenses)}</span></div></div>`) : "") + notesHtml();
    const loadTrend = async () => {
      const tr = await api(`trend/${sel}`);
      const st = s.institutes.find((r) => r.id === sel) || {};
      const fe = f.by_institute.find((r) => r.institute_id === sel) || {};
      $("#inst-kpis").innerHTML = `<span class="pill">Enrolled ${num(st.enrolled)} / ${num(st.seats)} seats</span> <span class="pill">Recovery ${pct(fe.recovery)}</span> <span class="pill">Pending ${rs(fe.pending)}</span>
        <button id="inst-stu">Students</button> <button id="inst-inv">Unpaid invoices</button>`;
      $("#inst-stu").onclick = () => drill("students", { institute_id: sel }, `Students · ${instName(sel)}`);
      $("#inst-inv").onclick = () => drill("invoices", { institute_id: sel, pending: 1 }, `Unpaid fees · ${instName(sel)}`);
      Charts.lines($("#c-trend"), { rows: tr.months, x: "month", xLabel: (r) => monthLabel(r.month), fmt: rs, axisFmt: rsAxis, height: 240,
        series: [{ key: "income", name: "Income", colorVar: "--series-1" }, { key: "expenses", name: "Spend", colorVar: "--series-2" }],
        extraTip: (r) => `Net: ${rs(r.income - r.expenses)}`,
        onClick: (r) => drill("lines", { month: r.month, company_id: sel, types: "income,income_other,expense,expense_depreciation,expense_direct_cost" }, `${instName(sel)} · ${monthLabel(r.month)}`) });
    };
    $("#inst-sel").onchange = (e) => { sel = +e.target.value; loadTrend(); };
    onDraw(() => {
      Charts.hbar($("#c-net"), { rows: net.institutes, label: "institute", fmt: rs,
        series: [{ key: "income", name: "Income", colorVar: "--series-1" }, { key: "expenses", name: "Spend", colorVar: "--series-2" }],
        endLabel: (r) => `net ${rs(r.income - r.expenses)}`, extraTip: (r) => `Net: ${rs(r.income - r.expenses)}`,
        onClick: (r) => { sel = r.id; $("#inst-sel").value = r.id; loadTrend(); } });
      loadTrend();
    });
  };

  pages.actions = async () => {
    const [ap, ar, bud, s, f] = await Promise.all([api("approvals"), api("aging", { kind: "receivable" }), api("budget"), api("strength"), api("fees")]);
    const t = state.settings.targets;
    const over = (bud.lines || []).filter((l) => l.used > 1);
    const lowRec = f.by_institute.filter((r) => r.recovery != null && r.recovery < t.recovery);
    page().innerHTML = `<h1>Action items</h1><p class="lead">Things waiting on someone. Each row opens the list of records, and each record opens in Odoo.</p>` +
      `<div class="grid g2">` + card("Waiting for approval", `${num(ap.total)} records`, '<div id="t-appr"></div>') +
      card("Overdue receivables", `${rs(ar.overdue)} overdue`, '<div id="t-ard"></div>') +
      card("Over budget", `${over.length} lines`, '<div id="t-over"></div>') +
      card("Fee recovery below target", `${lowRec.length} institutes`, '<div id="t-lowrec"></div>') + `</div>` + notesHtml();
    table($("#t-appr"), [{ key: "label", label: "Queue", left: true }, { key: "count", label: "Records", fmt: num }, { key: "amount", label: "Amount", fmt: (v) => (v ? rs(v) : "–") }],
      ap.items, { sortKey: "count", onRow: (r) => drill("approvals", { model: r.model, state: r.state, move_type: r.move_type || "" }, r.label) });
    table($("#t-ard"), [{ key: "bucket", label: "Age", left: true }, { key: "items", label: "Items", fmt: num }, { key: "amount", label: "Amount", fmt: rs }],
      ar.buckets.slice(1), { onRow: (r) => drill("open_items", { aging_kind: "receivable", bucket: r.index }, `Receivables · ${r.bucket}`) });
    table($("#t-over"), [{ key: "line", label: "Budget line", left: true }, { key: "planned", label: "Budget", fmt: rs }, { key: "actual", label: "Actual", fmt: rs }, { key: "used", label: "Used", fmt: (v) => `<span class="neg">${pct(v)}</span>` }],
      over, { sortKey: "used", onRow: (r) => drill("accounts", { bucket_type: "expense", bucket: r.line }, r.line) });
    if (!over.length) $("#t-over").innerHTML = `<div class="empty">${bud.available ? "No budget line is over budget." : esc((bud.notes || [])[0] || "No budgets found.")}</div>`;
    table($("#t-lowrec"), [{ key: "name", label: "Institute", left: true }, { key: "pending", label: "Pending", fmt: rs }, { key: "recovery", label: "Recovery", fmt: (v) => `${pct(v)} ${statusHtml(level(v, t.recovery), "")}` }],
      lowRec, { sortKey: "pending", onRow: (r) => drill("invoices", { institute_id: r.institute_id, pending: 1 }, `Unpaid fees · ${r.name}`) });
    if (!lowRec.length) $("#t-lowrec").innerHTML = '<div class="empty">Every institute meets the recovery target.</div>';
  };

  pages.datacheck = async () => {
    const u = await api("mapping/unmapped");
    page().innerHTML = `<h1>Data check</h1><p class="lead">Accounts with activity in this period that are not yet assigned to a dashboard category in <code>config/mapping.yaml</code>. Assigning them makes the income and spend breakdowns exact.</p>` +
      `<div class="grid g2">` + card("Unmapped income accounts", "", '<div id="t-ui"></div>') + card("Unmapped expense accounts", "", '<div id="t-ue"></div>') + `</div>` +
      section("Connection") + card(state.meta.mode === "live" ? "Live Odoo (read-only)" : "Demo data", "", `<p>${state.meta.mode === "live" ? `Reading from <b>${esc(state.meta.odoo_url)}</b> with a read-only API user. The app can only call search, read and read_group; any write is blocked in code before it reaches Odoo.` : "Figures reproduce the management deck. Records in drill-downs are synthetic. Add the Odoo connection settings to switch to live data."}</p><button id="clear-cache">Reload everything from Odoo</button>`) + notesHtml();
    const cols = [{ key: "code", label: "Code", left: true }, { key: "name", label: "Account", left: true }, { key: "amount", label: "Amount", fmt: rs }];
    const open = (r) => drill("lines", { account_id: r.account_id, account: `${r.code} ${r.name}` }, `${r.code} ${r.name}`);
    u.income.length ? table($("#t-ui"), cols, u.income, { sortKey: "amount", onRow: open }) : ($("#t-ui").innerHTML = '<div class="empty">None.</div>');
    u.expenses.length ? table($("#t-ue"), cols, u.expenses, { sortKey: "amount", onRow: open }) : ($("#t-ue").innerHTML = '<div class="empty">None.</div>');
    $("#clear-cache").onclick = refresh;
  };

  // ---------------------------------------------------------------- routing
  function go(p, sub) { location.hash = sub ? `${p}/${sub}` : p; }
  async function render() {
    const [p, sub] = (location.hash.slice(1) || "overview").split("/");
    state.page = pages[p] ? p : "overview";
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === state.page));
    $("#side").classList.remove("open");
    state.redraw = [];
    state.notes = new Set();
    $("#period-line").textContent = `${dlabel(state.f.df)} – ${dlabel(state.f.dt)} · ${pickerLabel()} · amounts in PKR`;
    page().innerHTML = '<div class="tiles">' + '<div class="skeleton"></div>'.repeat(4) + '</div><div class="skeleton" style="height:300px;margin-top:14px"></div>';
    try {
      await pages[state.page](sub);
      $("#updated").textContent = `Updated ${new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
    } catch (e) {
      page().innerHTML = `<div class="error"><b>Could not load this page.</b><br>${esc(e.message)}</div>`;
    }
  }
  function onFilterChange() {
    $("#picker-btn").textContent = pickerLabel() + " ▾";
    syncUrl();
    render();
    refreshBadge();
  }
  async function refreshBadge() {
    try {
      const a = await api("approvals");
      const b = $("#nav-actions");
      b.hidden = !a.total; b.textContent = a.total;
    } catch (_) { /* badge is optional */ }
  }
  async function refresh() {
    await fetch("/api/cache/clear", { method: "POST", credentials: "same-origin" });
    render(); refreshBadge();
  }

  // ---------------------------------------------------------------- settings
  const TILE_NAMES = { enrolled: "Students enrolled", income: "Total income", expenses: "Total spend", surplus: "Net surplus", funds: "Funds raised",
    collected: "Fees collected", pending: "Fees pending", cash: "Free cash", net_assets: "Net assets", approvals: "Waiting for approval",
    institutes: "Institutes", staff: "Staff", passouts: "Pass-outs" };
  function loadSettings() {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(LS) || "{}"); } catch (_) { saved = {}; }
    const d = DEFAULT_SETTINGS();
    state.settings = { ...d, ...saved, targets: { ...d.targets, ...(saved.targets || {}) }, alerts: { ...d.alerts, ...(saved.alerts || {}) } };
    applyTheme();
  }
  function applyTheme() {
    const t = state.settings.theme;
    if (t === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", t);
  }
  function openSettings() {
    const s = state.settings;
    const pctIn = (k, label, obj = "targets") => `<label>${esc(label)} <input type="number" step="1" min="0" max="100" data-${obj}="${k}" data-pct="1" value="${Math.round(s[obj][k] * 100)}"> %</label>`;
    $("#settings-body").innerHTML = `
      <fieldset><legend>Targets</legend><div class="opts">
        ${pctIn("fill_rate", "Seats filled")}${pctIn("recovery", "Fee recovery")}${pctIn("salaries_share", "Salaries share, at most")}${pctIn("surplus_margin", "Surplus margin")}
        <label>Cash runway <input type="number" min="0" step="1" data-targets="runway_months" value="${s.targets.runway_months}"> months</label></div></fieldset>
      <fieldset><legend>Alerts</legend><div class="opts">
        ${pctIn("overdue_share", "Flag when overdue receivables exceed", "alerts")}
        <label>Flag approvals untouched for <input type="number" min="1" data-alerts="approval_waiting_days" value="${s.alerts.approval_waiting_days}"> days</label></div></fieldset>
      <fieldset><legend>Overview tiles</legend><div class="opts">${Object.entries(TILE_NAMES).map(([k, v]) => `<label>${esc(v)} <input type="checkbox" data-tile="${k}" ${s.hidden.includes(k) ? "" : "checked"}></label>`).join("")}</div></fieldset>
      <fieldset><legend>Display</legend><div class="opts">
        <label>Theme <select id="set-theme"><option value="light">Light (high visibility)</option><option value="auto">Match system</option><option value="dark">Dark</option></select></label>
        <label>Amounts <select id="set-num"><option value="compact">Crore / million</option><option value="full">Full rupees</option></select></label></div></fieldset>
      <p class="muted small">Settings are saved in this browser. Organisation-wide defaults live in config/dashboard.yaml on the server.</p>`;
    $("#set-theme").value = s.theme; $("#set-num").value = s.numbers;
    $("#settings").hidden = false;
  }
  function saveSettings() {
    const s = state.settings;
    $$("#settings-body [data-targets]").forEach((i) => (s.targets[i.dataset.targets] = i.dataset.pct ? +i.value / 100 : +i.value));
    $$("#settings-body [data-alerts]").forEach((i) => (s.alerts[i.dataset.alerts] = i.dataset.pct ? +i.value / 100 : +i.value));
    s.hidden = $$("#settings-body [data-tile]").filter((i) => !i.checked).map((i) => i.dataset.tile);
    s.theme = $("#set-theme").value; s.numbers = $("#set-num").value;
    localStorage.setItem(LS, JSON.stringify(s));
    applyTheme();
    $("#settings").hidden = true;
    render();
  }

  // ---------------------------------------------------------------- boot
  async function boot() {
    const r = await fetch("/api/meta", { credentials: "same-origin" });
    state.meta = await r.json();
    state.config = state.meta.config || {};
    loadSettings();
    const m = $("#mode");
    m.textContent = state.meta.mode === "live" ? "Live Odoo data" : "Demo data";
    m.className = `mode ${state.meta.mode}`;
    $("#preset").innerHTML = presets().map((p) => `<option value="${p[0]}">${esc(p[1])}</option>`).join("");
    readUrl();
    $("#preset").value = state.f.preset;
    $("#compare").checked = state.f.compare;
    $("#picker-btn").textContent = pickerLabel() + " ▾";

    $("#preset").onchange = (e) => { applyPreset(e.target.value); if (e.target.value !== "custom") onFilterChange(); };
    const custom = () => { if ($("#df").value && $("#dt").value && $("#df").value <= $("#dt").value) { state.f.df = $("#df").value; state.f.dt = $("#dt").value; onFilterChange(); } };
    $("#df").onchange = custom; $("#dt").onchange = custom;
    $("#compare").onchange = (e) => { state.f.compare = e.target.checked; onFilterChange(); };
    $("#picker-btn").onclick = (e) => {
      e.stopPropagation();
      const p = $("#picker-panel");
      if (p.hidden) { buildPicker(); p.hidden = false; $("#picker-btn").setAttribute("aria-expanded", "true"); } else closePicker();
    };
    document.addEventListener("click", (e) => { if (!e.target.closest("#picker")) closePicker(); });
    $("#refresh").onclick = refresh;
    $("#menu").onclick = () => $("#side").classList.toggle("open");
    $("#scrim").onclick = closeDrawer;
    $("#drawer-close").onclick = closeDrawer;
    $("#drawer-csv").onclick = drawerCsv;
    let deb;
    $("#drawer-search").oninput = (e) => { clearTimeout(deb); deb = setTimeout(() => { const l = drawer.stack[drawer.stack.length - 1]; l.search = e.target.value; l.offset = 0; loadDrawer(); }, 300); };
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDrawer(); $("#settings").hidden = true; closePicker(); } });
    $("#settings-btn").onclick = openSettings;
    $("#settings-close").onclick = () => ($("#settings").hidden = true);
    $("#settings-save").onclick = saveSettings;
    $("#settings-reset").onclick = () => { localStorage.removeItem(LS); loadSettings(); openSettings(); render(); };
    window.addEventListener("hashchange", render);
    let rz;
    window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => state.redraw.forEach((f) => f()), 150); });
    syncUrl();
    render();
    refreshBadge();
  }
  boot().catch((e) => { document.getElementById("page").innerHTML = `<div class="error">${esc(e.message)}</div>`; });
})();
