(function () {
  const $ = (s) => document.querySelector(s);
  const state = { period: null, meta: null, loaded: {} };

  // ---------- formatting ----------
  const CR = 1e7, MN = 1e6;
  function rs(v) {
    if (v == null || isNaN(v)) return "–";
    const a = Math.abs(v);
    if (a >= CR) return `Rs ${(v / CR).toFixed(2)} Cr`;
    if (a >= 1e5) return `Rs ${(v / MN).toFixed(1)} M`;
    return "Rs " + Math.round(v).toLocaleString("en-PK");
  }
  const rsAxis = (v) => (v >= MN ? `${(v / MN).toFixed(0)} M` : Math.round(v).toLocaleString("en-PK"));
  const num = (v) => (v == null ? "–" : Math.round(v).toLocaleString("en-PK"));
  const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
  const monthLabel = (m) => new Date(m + "-01T00:00:00").toLocaleString("en-GB", { month: "short", year: "numeric" });
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function table(sel, head, rows, total) {
    const t = $(sel);
    t.innerHTML = `<thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>` +
      rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("") +
      (total ? `<tr class="total">${total.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>` : "") + "</tbody>";
  }

  function tile(label, value, sub) {
    return `<div class="tile"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div>` +
      (sub ? `<div class="sub">${esc(sub)}</div>` : "") + "</div>";
  }

  const notes = new Set();
  function addNotes(list) {
    (list || []).forEach((n) => notes.add(n));
    const d = $("#notes");
    d.hidden = notes.size === 0;
    d.querySelector("ul").innerHTML = [...notes].map((n) => `<li>${esc(n)}</li>`).join("");
  }

  async function api(path, params) {
    const q = new URLSearchParams(params || state.period).toString();
    const r = await fetch(`/api/${path}${q ? "?" + q : ""}`, { credentials: "same-origin" });
    if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
    const data = await r.json();
    addNotes(data.notes);
    return data;
  }

  function periodText() {
    const f = (d) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    return `${f(state.period.date_from)} to ${f(state.period.date_to)} · Rs`;
  }

  // ---------- tabs ----------
  const loaders = {
    async overview() {
      const o = await api("overview");
      $("#tab-overview .period-label").textContent = periodText();
      $("#tiles").innerHTML = [
        tile("Institutes", num(o.institutes.total), `${o.institutes.home} Karachi · ${o.institutes.outstation} outstation`),
        tile("Seats (strength)", num(o.seats), `${pct(o.fill_rate)} seats filled`),
        tile("Enrolled now", num(o.enrolled), `Pass-outs ${num(o.passouts)}+`),
        tile("Staff", num(o.staff.total), `${num(o.staff.head_office)} at Head Office`),
        tile("Total income", rs(o.income), "donations, zakat, fees, profit"),
        tile("Total expenses", rs(o.expenses), o.salaries_share != null ? `salaries ${pct(o.salaries_share)} of spend` : ""),
        tile("Net surplus", rs(o.surplus), "income minus expenses"),
        tile("Fees pending", rs(o.fees_pending), `recovery ${pct(o.recovery)}`),
      ].join("");
      $("#footline").textContent = `Net assets ${rs(o.net_assets)} · Free cash runway ` +
        (o.runway_months != null ? `${o.runway_months.toFixed(1)} months after restricted funds` : "–");
    },

    async students() {
      const [s, f] = await Promise.all([api("strength"), api("fees")]);
      const reg = s.regions;
      const sum = (k) => reg.reduce((a, r) => a + r[k], 0);
      table("#t-regions", ["Location", "No. of inst.", "Seats", "Enrolled", "Filled", "Fee collection", "Fees pending"],
        reg.map((r) => [r.region, r.institutes, num(r.seats), num(r.enrolled), pct(r.seats ? r.enrolled / r.seats : null), rs(r.collected), rs(r.pending)]),
        ["All institutes", sum("institutes"), num(sum("seats")), num(sum("enrolled")), pct(sum("seats") ? sum("enrolled") / sum("seats") : null), rs(sum("collected")), rs(sum("pending"))]);
      Charts.hbar($("#c-strength"), {
        rows: s.institutes, label: "institute", track: { key: "seats", name: "Seats" },
        series: [{ key: "enrolled", name: "Enrolled", colorVar: "--series-1" }], fmt: num,
        endLabel: (r) => `${num(r.enrolled)} / ${num(r.seats)}`,
        extraTip: (r) => `Filled: ${pct(r.seats ? r.enrolled / r.seats : null)}`,
      });

      const t = f.totals;
      $("#fees-lead").textContent = `${rs(t.collected)} collected, ${rs(t.pending)} still pending · recovery ${pct(t.recovery)} · ` +
        `${num(t.students_with_dues)} of ${num(t.billed_students)} billed students have dues`;
      const feeSeries = [{ key: "collected", name: "Collected", colorVar: "--series-1" }, { key: "pending", name: "Pending", colorVar: "--series-2" }];
      const recTip = (r) => `Recovery: ${pct(r.recovery)}`;
      Charts.hbar($("#c-fees-inst"), { rows: f.by_institute, label: "name", series: feeSeries, fmt: rs, extraTip: recTip });
      Charts.hbar($("#c-fees-course"), { rows: f.by_course, label: "name", series: feeSeries, fmt: rs, extraTip: recTip });
      const low = [...f.by_institute].filter((r) => r.recovery != null).sort((a, b) => a.recovery - b.recovery).slice(0, 4);
      table("#t-low-recovery", ["Institute", "Pending", "Recovery"], low.map((r) => [r.name, rs(r.pending), pct(r.recovery)]));
      const most = [...f.by_course].sort((a, b) => b.pending - a.pending).slice(0, 4);
      table("#t-most-pending", ["Course", "Pending", "Recovery"], most.map((r) => [r.name, rs(r.pending), pct(r.recovery)]));
      Charts.columns($("#c-slabs"), {
        rows: f.slabs, label: "slab", series: [{ key: "amount", name: "Amount pending", colorVar: "--series-2" }],
        fmt: rs, axisFmt: rsAxis, extraTip: (r) => `Students: ${num(r.students)}`, height: 240,
      });
      const amt = f.slabs.reduce((a, r) => a + r.amount, 0);
      table("#t-slabs", ["Slab (Rs)", "Students", "Amount", "Share"],
        f.slabs.map((r) => [r.slab, num(r.students), rs(r.amount), pct(amt ? r.amount / amt : null)]),
        ["Total", num(f.slabs.reduce((a, r) => a + r.students, 0)), rs(amt), "100%"]);
    },

    async income() {
      const i = await api("income");
      $("#income-lead").textContent = `${rs(i.total)} income, ${pct(i.total ? i.head_office_total / i.total : null)} of it raised at Head Office`;
      Charts.hbar($("#c-income"), {
        rows: i.sources, label: "source", fmt: rs,
        series: [{ key: "institutes", name: "At institutes", colorVar: "--series-1" }, { key: "head_office", name: "At Head Office", colorVar: "--series-2" }],
      });
      const ho = i.sources.filter((r) => r.head_office);
      table("#t-ho-income", ["Head Office income", "Amount"], ho.map((r) => [r.source, rs(r.head_office)]), ["Total", rs(i.head_office_total)]);
      const funds = i.funds_national + i.funds_international;
      $("#funds-tiles").innerHTML = [
        tile("Funds raised", rs(funds), `${pct(funds ? i.funds_international / funds : null)} from abroad`),
        tile("National", rs(i.funds_national), `${pct(funds ? i.funds_national / funds : null)} of funds`),
        tile("International", rs(i.funds_international), `${pct(funds ? i.funds_international / funds : null)} of funds`),
      ].join("");
      const rows = i.funds.map((r) => ({ ...r, national: r.scope === "national" ? r.amount : 0, international: r.scope === "international" ? r.amount : 0 }));
      Charts.hbar($("#c-funds"), {
        rows, label: "category", fmt: rs,
        series: [{ key: "national", name: "National", colorVar: "--series-1" }, { key: "international", name: "International", colorVar: "--series-2" }],
      });
    },

    async finance() {
      const [m, n] = await Promise.all([api("monthly"), api("institute-net")]);
      const months = m.months.map((r) => ({ ...r, label: monthLabel(r.month) }));
      const ser = [{ key: "income", name: "Income", colorVar: "--series-1" }, { key: "expenses", name: "Expenses", colorVar: "--series-2" }];
      const netTip = (r) => `Net: ${rs(r.income - r.expenses)}`;
      Charts.columns($("#c-monthly"), { rows: months, label: "label", series: ser, fmt: rs, axisFmt: rsAxis, extraTip: netTip });
      const tot = months.reduce((a, r) => a + r.income - r.expenses, 0);
      table("#t-monthly", ["Month", "Income", "Expenses", "Net"], months.map((r) => [r.label, rs(r.income), rs(r.expenses), rs(r.income - r.expenses)]), ["Period", "", "", rs(tot)]);
      Charts.columns($("#c-inst-net"), { rows: n.institutes, label: "institute", series: ser, fmt: rs, axisFmt: rsAxis, extraTip: netTip, rotate: true, height: 340 });

      const sel = $("#trend-inst");
      if (!sel.options.length) {
        sel.innerHTML = state.meta.institutes.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
        sel.addEventListener("change", () => loadTrend());
      }
      await loadTrend();
    },

    async spend() {
      const [e, p] = await Promise.all([api("expenses"), api("purchases")]);
      $("#exp-tiles").innerHTML = [
        tile("Total expenses", rs(e.total), ""),
        tile("Salaries (institutes + HO)", rs(e.salaries), `${pct(e.total ? e.salaries / e.total : null)} of all spend`),
        tile("Cost per student", e.cost_per_student_month != null ? rs(e.cost_per_student_month) : "–", "per month, all-in"),
      ].join("");
      const cats = [...e.categories].sort((a, b) => b.amount - a.amount);
      Charts.hbar($("#c-expenses"), { rows: cats, label: "category", series: [{ key: "amount", name: "Amount", colorVar: "--series-1" }], fmt: rs,
        extraTip: (r) => `Share: ${pct(e.total ? r.amount / e.total : null)}` });
      const top3 = p.vendors.slice(0, 3).reduce((a, r) => a + r.amount, 0);
      $("#vendor-lead").textContent = `${rs(p.total)} across ${num(p.vendor_count)} vendors · top 3 vendors take ${pct(p.total ? top3 / p.total : null)} of purchase spend`;
      Charts.hbar($("#c-vendors"), { rows: p.vendors, label: "vendor", series: [{ key: "amount", name: "Business", colorVar: "--series-1" }], fmt: rs,
        extraTip: (r) => `POs: ${num(r.orders)}` });
      table("#t-vendors", ["Vendor", "POs", "Business", "Share"], p.vendors.slice(0, 5).map((r) => [r.vendor, num(r.orders), rs(r.amount), pct(p.total ? r.amount / p.total : null)]));
    },

    async balance() {
      const b = await api("balance", { as_of: state.period.date_to });
      $("#bal-tiles").innerHTML = [
        tile("Net assets", rs(b.net_assets), `liabilities ${pct(b.total_assets ? b.total_liabilities / b.total_assets : null)} of assets`),
        tile("Free cash runway", b.runway_months != null ? `${b.runway_months.toFixed(1)} months` : "–", "bank + TDRs less restricted"),
        tile("As of", new Date(state.period.date_to + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }), ""),
      ].join("");
      table("#t-assets", ["Assets", "Amount"], b.assets.map((r) => [r.line, rs(r.amount)]), ["Total assets", rs(b.total_assets)]);
      table("#t-liabs", ["Liabilities", "Amount"], b.liabilities.map((r) => [r.line, rs(r.amount)]), ["Total liabilities", rs(b.total_liabilities)]);
    },
  };

  async function loadTrend() {
    const id = $("#trend-inst").value;
    const t = await api(`trend/${id}`, { date_to: state.period.date_to });
    Charts.columns($("#c-trend"), {
      rows: t.months.map((r) => ({ ...r, label: monthLabel(r.month) })), label: "label", fmt: rs, axisFmt: rsAxis,
      series: [{ key: "income", name: "Income", colorVar: "--series-1" }, { key: "expenses", name: "Expenses", colorVar: "--series-2" }],
      extraTip: (r) => `Net: ${rs(r.income - r.expenses)}`,
    });
  }

  async function show(tab) {
    document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === tab));
    document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== `tab-${tab}`));
    history.replaceState(null, "", `#${tab}`);
    if (state.loaded[tab]) return;
    try {
      await loaders[tab]();
      state.loaded[tab] = true;
    } catch (err) {
      $(`#tab-${tab}`).insertAdjacentHTML("beforeend", `<p class="error">Could not load: ${esc(err.message)}</p>`);
    }
  }

  async function init() {
    state.meta = await api("meta", {});
    const mode = $("#mode");
    mode.hidden = false;
    mode.className = `mode ${state.meta.mode}`;
    mode.textContent = state.meta.mode === "live" ? "Live · read-only" : "Demo data";
    const form = $("#period");
    state.period = { ...state.meta.default_period };
    form.date_from.value = state.period.date_from;
    form.date_to.value = state.period.date_to;
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      state.period = { date_from: form.date_from.value, date_to: form.date_to.value };
      state.loaded = {};
      notes.clear();
      addNotes([]);
      show(location.hash.slice(1) || "overview");
    });
    document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
    let resize;
    window.addEventListener("resize", () => {
      clearTimeout(resize);
      resize = setTimeout(() => { const t = location.hash.slice(1) || "overview"; state.loaded[t] = false; show(t); }, 250);
    });
    show(location.hash.slice(1) || "overview");
  }

  init().catch((e) => document.querySelector("main").insertAdjacentHTML("afterbegin", `<p class="error">${esc(e.message)}</p>`));
})();
