/* Small hand-rolled SVG charts: horizontal bars (stacked or bullet) and grouped columns.
   Thin marks, rounded data ends, 2px gaps between stacked segments, hover tooltips. */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const css = (v) => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(v).trim();
  const tip = () => document.getElementById("tip");

  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function bindTip(node, text) {
    node.addEventListener("mousemove", (e) => {
      const t = tip();
      t.textContent = text;
      t.hidden = false;
      const x = Math.min(e.clientX + 14, window.innerWidth - t.offsetWidth - 8);
      t.style.left = x + "px";
      t.style.top = e.clientY + 14 + "px";
    });
    node.addEventListener("mouseleave", () => (tip().hidden = true));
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

  // rounded-end bar path: rounding only on the data end (right for hbar, top for column)
  function hPath(x, y, w, h, r) {
    if (w <= 0) return "";
    r = Math.min(r, w, h / 2);
    return `M${x},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${h - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`;
  }
  function vPath(x, y, w, h, r) {
    if (h <= 0) return "";
    r = Math.min(r, h, w / 2);
    return `M${x},${y + h}v${-(h - r)}a${r},${r} 0 0 1 ${r},${-r}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${h - r}z`;
  }

  function legend(container, series) {
    if (series.length < 2) return;
    const d = document.createElement("div");
    d.className = "legend";
    d.innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("");
    container.appendChild(d);
  }

  /* opts: rows, label (key), series [{key,name,color}], fmt, track {key,name} (bullet), labelWidth */
  function hbar(container, opts) {
    container.innerHTML = "";
    const rows = opts.rows || [];
    if (!rows.length) { container.innerHTML = '<div class="empty">No data for this period.</div>'; return; }
    const series = opts.series.map((s) => ({ ...s, color: s.color || css(s.colorVar) }));
    const legendSeries = opts.track ? [{ name: opts.track.name, color: css("--track") }, ...series] : series;
    legend(container, legendSeries);
    const W = Math.max(container.clientWidth, 420);
    const LW = opts.labelWidth || Math.min(240, W * 0.36);
    const VW = 90, rowH = 26, barH = 14, top = 4;
    const H = top + rows.length * rowH;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img" }, container);
    const total = (r) => opts.track ? r[opts.track.key] : series.reduce((a, s) => a + (r[s.key] || 0), 0);
    const max = niceMax(Math.max(...rows.map((r) => Math.max(total(r), ...series.map((s) => r[s.key] || 0)))));
    const plotW = W - LW - VW;
    const sx = (v) => (v / max) * plotW;
    rows.forEach((r, i) => {
      const y = top + i * rowH + (rowH - barH) / 2;
      const lab = el("text", { x: LW - 8, y: y + barH / 2 + 4, "text-anchor": "end" }, svg);
      lab.textContent = r[opts.label].length > 38 ? r[opts.label].slice(0, 36) + "…" : r[opts.label];
      let tipText = r[opts.label];
      if (opts.track) {
        el("path", { d: hPath(LW, y, sx(r[opts.track.key] || 0), barH, 4), fill: css("--track") }, svg);
        tipText += `\n${opts.track.name}: ${opts.fmt(r[opts.track.key])}`;
      }
      let x = LW;
      const parts = series.filter((s) => (r[s.key] || 0) > 0);
      parts.forEach((s, k) => {
        const w = sx(r[s.key]);
        const last = k === parts.length - 1;
        const gap = last ? 0 : 2;
        const d = last ? hPath(x, y, w, barH, 4) : `M${x},${y}h${Math.max(w - gap, 0)}v${barH}h${-Math.max(w - gap, 0)}z`;
        el("path", { d, fill: s.color }, svg);
        x += w;
      });
      series.forEach((s) => (tipText += `\n${s.name}: ${opts.fmt(r[s.key] || 0)}`));
      if (opts.extraTip) tipText += "\n" + opts.extraTip(r);
      const endX = LW + sx(opts.track ? Math.max(total(r), x - LW) : total(r)) + 6;
      const v = el("text", { x: endX, y: y + barH / 2 + 4, class: "val" }, svg);
      v.textContent = opts.endLabel ? opts.endLabel(r) : opts.fmt(total(r));
      const hit = el("rect", { x: 0, y: top + i * rowH, width: W, height: rowH, fill: "transparent" }, svg);
      bindTip(hit, tipText);
    });
  }

  /* opts: rows, label, series [{key,name,color}], fmt, axisFmt */
  function columns(container, opts) {
    container.innerHTML = "";
    const rows = opts.rows || [];
    if (!rows.length) { container.innerHTML = '<div class="empty">No data for this period.</div>'; return; }
    const series = opts.series.map((s) => ({ ...s, color: s.color || css(s.colorVar) }));
    legend(container, series);
    const W = Math.max(container.clientWidth, 420);
    const H = opts.height || 280, L = 64, B = opts.rotate ? 120 : 30, T = 10, R = 8;
    const svg = el("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img" }, container);
    const raw = Math.max(...rows.flatMap((r) => series.map((s) => r[s.key] || 0)));
    const max = niceStep(raw / 4) * 4;
    const plotH = H - B - T, plotW = W - L - R;
    const sy = (v) => (v / max) * plotH;
    for (let k = 0; k <= 4; k++) {
      const v = (max / 4) * k, y = T + plotH - sy(v);
      el("line", { x1: L, x2: W - R, y1: y, y2: y, stroke: css("--grid") }, svg);
      const t = el("text", { x: L - 6, y: y + 4, "text-anchor": "end" }, svg);
      t.textContent = (opts.axisFmt || opts.fmt)(v);
    }
    const band = plotW / rows.length;
    const bw = Math.min(28, (band * 0.7) / series.length);
    rows.forEach((r, i) => {
      const cx = L + band * i + band / 2;
      const gx = cx - (bw * series.length + 2 * (series.length - 1)) / 2;
      let tipText = r[opts.label];
      series.forEach((s, k) => {
        const v = r[s.key] || 0, h = sy(v);
        el("path", { d: vPath(gx + k * (bw + 2), T + plotH - h, bw, h, 4), fill: s.color }, svg);
        tipText += `\n${s.name}: ${opts.fmt(v)}`;
      });
      if (opts.extraTip) tipText += "\n" + opts.extraTip(r);
      const lab = el("text", { x: cx, y: T + plotH + 16, "text-anchor": opts.rotate ? "end" : "middle" }, svg);
      if (opts.rotate) lab.setAttribute("transform", `rotate(-40 ${cx} ${T + plotH + 16})`);
      const s = r[opts.label];
      lab.textContent = s.length > 22 ? s.slice(0, 20) + "…" : s;
      const hit = el("rect", { x: L + band * i, y: T, width: band, height: plotH + B - 4, fill: "transparent" }, svg);
      bindTip(hit, tipText);
    });
    el("line", { x1: L, x2: W - R, y1: T + plotH, y2: T + plotH, stroke: css("--border") }, svg);
  }

  window.Charts = { hbar, columns };
})();
