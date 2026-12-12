/* Hand-rolled SVG charts for the THF dashboard.
   Thin marks, rounded data ends anchored to the baseline, 2px surface gaps between
   stacked segments, recessive grid, hover tooltips, and click-through on every mark. */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const tip = () => document.getElementById("tip");

  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) if (attrs[k] != null) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function showTip(e, text) {
    const t = tip();
    t.textContent = text;
    t.hidden = false;
    const x = Math.min(e.clientX + 14, window.innerWidth - t.offsetWidth - 8);
    const y = Math.min(e.clientY + 14, window.innerHeight - t.offsetHeight - 8);
    t.style.left = x + "px";
    t.style.top = y + "px";
  }
  const hideTip = () => (tip().hidden = true);

  function bind(node, text, onClick) {
    node.addEventListener("mousemove", (e) => showTip(e, typeof text === "function" ? text() : text));
    node.addEventListener("mouseleave", hideTip);
    if (onClick) {
      node.style.cursor = "pointer";
      node.setAttribute("tabindex", "0");
      node.setAttribute("role", "button");
      node.addEventListener("click", () => { hideTip(); onClick(); });
      node.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(); } });
    }
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function niceStep(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }

  // rounded only on the data end (right for hbar, top for columns)
  function hPath(x, y, w, h, r) {
    if (w <= 0.5) return "";
    r = Math.min(r, w, h / 2);
    return `M${x},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${h - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`;
  }
  function vPath(x, y, w, h, r) {
    if (h <= 0.5) return "";
    r = Math.min(r, h, w / 2);
    return `M${x},${y + h}v${-(h - r)}a${r},${r} 0 0 1 ${r},${-r}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${h - r}z`;
  }
  const rect = (x, y, w, h) => (w <= 0.5 || h <= 0.5 ? "" : `M${x},${y}h${w}v${h}h${-w}z`);

  function legend(container, series) {
    if (series.length < 2) return;
    const d = document.createElement("div");
    d.className = "legend";
    series.forEach((s) => {
      const sp = document.createElement("span");
      const i = document.createElement("i");
      i.style.background = s.color;
      sp.append(i, document.createTextNode(s.name));
      d.appendChild(sp);
    });
    container.appendChild(d);
  }

  const resolve = (series) => series.map((s) => ({ ...s, color: s.color || css(s.colorVar) }));
  const trunc = (s, n) => (String(s).length > n ? String(s).slice(0, n - 1) + "…" : String(s));
  const empty = (c) => (c.innerHTML = '<div class="empty">No data for this selection.</div>');

  /* Horizontal bars. opts: rows, label, series [{key,name,colorVar}], fmt,
     track {key,name} (bullet background), target (0..1 marker on track rows),
     onClick(row, seriesKey), endLabel(row), extraTip(row), labelWidth, maxLabel */
  function hbar(container, opts) {
    container.innerHTML = "";
    const rows = opts.rows || [];
    if (!rows.length) return empty(container);
    const series = resolve(opts.series);
    legend(container, opts.track ? [{ name: opts.track.name, color: css("--track") }, ...series] : series);
    const W = Math.max(container.clientWidth, 360);
    const LW = opts.labelWidth || Math.min(230, W * 0.34);
    const VW = opts.valueWidth || 96, rowH = opts.rowH || 34, barH = 20, top = 2;
    const H = top + rows.length * rowH;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img" }, container);
    const total = (r) => series.reduce((a, s) => a + Math.max(r[s.key] || 0, 0), 0);
    const max = niceMax(Math.max(...rows.map((r) => Math.max(opts.track ? r[opts.track.key] || 0 : 0, total(r)))));
    const plotW = W - LW - VW;
    const sx = (v) => (Math.max(v, 0) / max) * plotW;
    rows.forEach((r, i) => {
      const y = top + i * rowH + (rowH - barH) / 2;
      const lab = el("text", { x: LW - 8, y: y + barH / 2 + 5, "text-anchor": "end" }, svg);
      lab.textContent = trunc(r[opts.label], opts.maxLabel || 34);
      let tipText = r[opts.label];
      if (opts.track) {
        el("path", { d: hPath(LW, y, sx(r[opts.track.key] || 0), barH, 4), fill: css("--track") }, svg);
        tipText += `\n${opts.track.name}: ${opts.fmt(r[opts.track.key])}`;
      }
      const parts = series.filter((s) => (r[s.key] || 0) > 0);
      let x = LW;
      parts.forEach((s, k) => {
        const w = sx(r[s.key]);
        const last = k === parts.length - 1;
        const d = last ? hPath(x, y, w, barH, 4) : rect(x, y, Math.max(w - 2, 0), barH);
        const seg = el("path", { d, fill: s.color, class: "mark" }, svg);
        if (opts.onClick && parts.length > 1) {
          bind(seg, `${r[opts.label]}\n${s.name}: ${opts.fmt(r[s.key])}\nClick to open records`, () => opts.onClick(r, s.key));
        }
        x += w;
      });
      if (opts.target != null && opts.track && r[opts.track.key]) {
        const tx = LW + sx(r[opts.track.key] * opts.target);
        el("line", { x1: tx, x2: tx, y1: y - 3, y2: y + barH + 3, stroke: css("--text-secondary"), "stroke-width": 1.5 }, svg);
      }
      series.forEach((s) => (tipText += `\n${s.name}: ${opts.fmt(r[s.key] || 0)}`));
      if (opts.extraTip) tipText += "\n" + opts.extraTip(r);
      if (opts.onClick) tipText += "\nClick to open records";
      const endX = LW + Math.max(sx(opts.track ? r[opts.track.key] || 0 : 0), x - LW) + 6;
      const v = el("text", { x: endX, y: y + barH / 2 + 5, class: "val" }, svg);
      v.textContent = opts.endLabel ? opts.endLabel(r) : opts.fmt(total(r));
      const hit = el("rect", { x: 0, y: top + i * rowH, width: LW, height: rowH, fill: "transparent" }, svg);
      bind(hit, tipText, opts.onClick && (() => opts.onClick(r, null)));
      if (!(opts.onClick && parts.length > 1)) {
        const hit2 = el("rect", { x: LW, y: top + i * rowH, width: W - LW, height: rowH, fill: "transparent" }, svg);
        bind(hit2, tipText, opts.onClick && (() => opts.onClick(r, parts[0] && parts[0].key)));
      }
    });
  }

  /* Grouped columns. opts: rows, label, series, fmt, axisFmt, height, rotate, onClick(row, seriesKey), xLabel(row) */
  function columns(container, opts) {
    container.innerHTML = "";
    const rows = opts.rows || [];
    if (!rows.length) return empty(container);
    const series = resolve(opts.series);
    legend(container, series);
    const W = Math.max(container.clientWidth, 360);
    const H = opts.height || 300, L = 74, B = opts.rotate ? 110 : 28, T = 10, R = 8;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img" }, container);
    const vals = rows.flatMap((r) => series.map((s) => r[s.key] || 0));
    const hiRaw = Math.max(0, ...vals), loRaw = Math.min(0, ...vals);
    const step = niceStep((hiRaw - loRaw) / 4 || 1);
    const hi = Math.ceil(hiRaw / step) * step || step, lo = Math.floor(loRaw / step) * step;
    const plotH = H - B - T, plotW = W - L - R;
    const sy = (v) => T + plotH - ((v - lo) / (hi - lo)) * plotH;
    for (let v = lo; v <= hi + 1e-9; v += step) {
      const y = sy(v);
      el("line", { x1: L, x2: W - R, y1: y, y2: y, stroke: css("--grid") }, svg);
      el("text", { x: L - 6, y: y + 4, "text-anchor": "end" }, svg).textContent = (opts.axisFmt || opts.fmt)(v);
    }
    const band = plotW / rows.length;
    const bw = Math.max(4, Math.min(26, (band * 0.72 - 2 * (series.length - 1)) / series.length));
    rows.forEach((r, i) => {
      const cx = L + band * i + band / 2;
      const gx = cx - (bw * series.length + 2 * (series.length - 1)) / 2;
      let tipText = opts.xLabel ? opts.xLabel(r) : r[opts.label];
      series.forEach((s, k) => {
        const v = r[s.key] || 0;
        const y0 = sy(0), y1 = sy(v);
        const x = gx + k * (bw + 2);
        const d = v >= 0 ? vPath(x, y1, bw, y0 - y1, 3) : rect(x, y0, bw, y1 - y0);
        const m = el("path", { d, fill: s.color, class: "mark" }, svg);
        if (opts.onClick && series.length > 1) bind(m, `${tipText}\n${s.name}: ${opts.fmt(v)}\nClick to open records`, () => opts.onClick(r, s.key));
        tipText += `\n${s.name}: ${opts.fmt(v)}`;
      });
      if (opts.extraTip) tipText += "\n" + opts.extraTip(r);
      const lx = el("text", { x: cx, y: T + plotH + 16, "text-anchor": opts.rotate ? "end" : "middle" }, svg);
      if (opts.rotate) lx.setAttribute("transform", `rotate(-40 ${cx} ${T + plotH + 16})`);
      lx.textContent = trunc(opts.xLabel ? opts.xLabel(r) : r[opts.label], 22);
      const hit = el("rect", { x: L + band * i, y: T + plotH + 2, width: band, height: B - 4, fill: "transparent" }, svg);
      bind(hit, tipText + (opts.onClick ? "\nClick to open records" : ""), opts.onClick && (() => opts.onClick(r, null)));
      if (!(opts.onClick && series.length > 1)) {
        const hit2 = el("rect", { x: L + band * i, y: T, width: band, height: plotH, fill: "transparent" }, svg);
        bind(hit2, tipText + (opts.onClick ? "\nClick to open records" : ""), opts.onClick && (() => opts.onClick(r, series[0].key)));
      }
    });
    el("line", { x1: L, x2: W - R, y1: sy(0), y2: sy(0), stroke: css("--axis") }, svg);
  }

  /* Lines with a crosshair. opts: rows, x (key), xLabel(row), series, fmt, axisFmt, height, onClick(row) */
  function lines(container, opts) {
    container.innerHTML = "";
    const rows = opts.rows || [];
    if (!rows.length) return empty(container);
    const series = resolve(opts.series);
    legend(container, series);
    const W = Math.max(container.clientWidth, 360);
    const H = opts.height || 280, L = 74, B = 28, T = 12, R = 16;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img" }, container);
    const vals = rows.flatMap((r) => series.map((s) => r[s.key] || 0));
    const hiRaw = Math.max(0, ...vals), loRaw = Math.min(0, ...vals);
    const step = niceStep((hiRaw - loRaw) / 4 || 1);
    const hi = Math.ceil(hiRaw / step) * step || step, lo = Math.floor(loRaw / step) * step;
    const plotH = H - B - T, plotW = W - L - R;
    const sy = (v) => T + plotH - ((v - lo) / (hi - lo)) * plotH;
    const sx = (i) => L + (rows.length === 1 ? plotW / 2 : (i / (rows.length - 1)) * plotW);
    for (let v = lo; v <= hi + 1e-9; v += step) {
      el("line", { x1: L, x2: W - R, y1: sy(v), y2: sy(v), stroke: css("--grid") }, svg);
      el("text", { x: L - 6, y: sy(v) + 4, "text-anchor": "end" }, svg).textContent = (opts.axisFmt || opts.fmt)(v);
    }
    el("line", { x1: L, x2: W - R, y1: sy(0), y2: sy(0), stroke: css("--axis") }, svg);
    const every = Math.ceil(rows.length / Math.max(1, Math.floor(plotW / 70)));
    rows.forEach((r, i) => {
      if (i % every) return;
      el("text", { x: sx(i), y: H - 8, "text-anchor": "middle" }, svg).textContent = opts.xLabel ? opts.xLabel(r) : r[opts.x];
    });
    series.forEach((s) => {
      const d = rows.map((r, i) => `${i ? "L" : "M"}${sx(i)},${sy(r[s.key] || 0)}`).join("");
      el("path", { d, fill: "none", stroke: s.color, "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
      if (rows.length <= 24) rows.forEach((r, i) => el("circle", { cx: sx(i), cy: sy(r[s.key] || 0), r: 4.5, fill: s.color, stroke: css("--surface-1"), "stroke-width": 2 }, svg));
    });
    const cross = el("line", { y1: T, y2: T + plotH, stroke: css("--axis"), "stroke-dasharray": "3 3", visibility: "hidden" }, svg);
    const band = rows.length > 1 ? plotW / (rows.length - 1) : plotW;
    rows.forEach((r, i) => {
      const hit = el("rect", { x: sx(i) - band / 2, y: T, width: band, height: plotH, fill: "transparent" }, svg);
      let t = opts.xLabel ? opts.xLabel(r) : r[opts.x];
      series.forEach((s) => (t += `\n${s.name}: ${opts.fmt(r[s.key] || 0)}`));
      if (opts.extraTip) t += "\n" + opts.extraTip(r);
      if (opts.onClick) t += "\nClick to open records";
      bind(hit, t, opts.onClick && (() => opts.onClick(r)));
      hit.addEventListener("mouseenter", () => { cross.setAttribute("x1", sx(i)); cross.setAttribute("x2", sx(i)); cross.setAttribute("visibility", "visible"); });
      hit.addEventListener("mouseleave", () => cross.setAttribute("visibility", "hidden"));
    });
  }

  /* Tiny trend line for KPI tiles. */
  function spark(container, values, colorVar) {
    container.innerHTML = "";
    if (!values || values.length < 2) return;
    const W = 120, H = 30;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" }, container);
    const hi = Math.max(...values), lo = Math.min(...values);
    const sy = (v) => H - 3 - ((v - lo) / (hi - lo || 1)) * (H - 6);
    const sx = (i) => 2 + (i / (values.length - 1)) * (W - 4);
    el("path", { d: values.map((v, i) => `${i ? "L" : "M"}${sx(i)},${sy(v)}`).join(""), fill: "none", stroke: css(colorVar || "--series-1"), "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" }, svg);
    el("circle", { cx: sx(values.length - 1), cy: sy(values[values.length - 1]), r: 2.5, fill: css(colorVar || "--series-1") }, svg);
  }

  window.Charts = { hbar, columns, lines, spark, hideTip };
})();
