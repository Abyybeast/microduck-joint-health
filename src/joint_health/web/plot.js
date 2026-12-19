/* plot.js: MATLAB-style axes on a 2D canvas.
 * Adapted from the interactive-physics-sim skill's plot.js and sim-core.js (niceTicks):
 * stacked axes over a time window, with series given as (t, y) arrays so that recorded
 * runs can be drawn on the same axes as the live one. */
(function (root) {
  "use strict";
  const COLORS = ["#0072BD", "#D95319", "#EDB120", "#7E2F8E", "#77AC30", "#4DBEEE", "#A2142F"]; // MATLAB ColorOrder
  const FONT = "11px Helvetica, Arial, sans-serif";
  const INK = "#262626", GRID = "#e6e6e6";

  /** MATLAB-like "nice" ticks: step 1/2/5 x 10^k, about n of them inside [min, max]. */
  function niceTicks(min, max, n = 5) {
    let lo = min, hi = max;
    if (!(hi - lo > 0)) { const r = Math.abs(hi) || 1; lo = hi - r / 2; hi = hi + r / 2; }
    const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), nr = raw / mag;
    const step = (nr < 1.5 ? 1 : nr < 3 ? 2 : nr < 7 ? 5 : 10) * mag;
    const dec = Math.max(0, -Math.floor(Math.log10(step)) + 1);
    const ticks = [];
    for (let k = Math.ceil(lo / step - 1e-9); k <= Math.floor(hi / step + 1e-9); k++) ticks.push(Number((k * step).toFixed(dec)) + 0);
    return { step, ticks };
  }

  /** Number with fixed decimals; never "-0.00"; "–" when there is no value. */
  function fmt(v, d = 2) {
    if (v === null || v === undefined || !Number.isFinite(v)) return "\u2013";
    let s = v.toFixed(d);
    if (/^-0(\.0+)?$/.test(s)) s = s.slice(1);
    return s;
  }

  function fit(canvas) {
    const dpr = root.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight, ctx = canvas.getContext("2d");
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, w, h);
    return { ctx, w, h };
  }

  function frame(ctx, r, xt, yt, X, Y, o) {
    ctx.font = FONT;
    ctx.lineWidth = 1;
    ctx.setLineDash([]);
    ctx.strokeStyle = GRID;
    ctx.beginPath();
    for (const v of xt) { const px = Math.round(X(v)) + 0.5; ctx.moveTo(px, r.y); ctx.lineTo(px, r.y + r.h); }
    for (const v of yt) { const py = Math.round(Y(v)) + 0.5; ctx.moveTo(r.x, py); ctx.lineTo(r.x + r.w, py); }
    ctx.stroke();
    ctx.strokeStyle = INK;
    ctx.strokeRect(Math.round(r.x) + 0.5, Math.round(r.y) + 0.5, Math.round(r.w), Math.round(r.h));
    ctx.fillStyle = INK;
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (const v of yt) ctx.fillText(String(v), r.x - 4, Y(v));
    if (o.xticks !== false) {
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      for (const v of xt) ctx.fillText(String(v), X(v), r.y + r.h + 3);
      if (o.xlabel) ctx.fillText(o.xlabel, r.x + r.w / 2, r.y + r.h + 15);
    }
    if (o.title) {
      ctx.font = "bold " + FONT; ctx.textAlign = "left"; ctx.textBaseline = "bottom";
      ctx.fillText(o.title, r.x, r.y - 3);
      ctx.font = FONT;
    }
  }

  function swatch(ctx, s, x0, x1, y) {
    ctx.strokeStyle = s.color; ctx.globalAlpha = s.alpha || 1; ctx.lineWidth = 1.4;
    ctx.setLineDash(s.dash ? [4, 3] : []);
    ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
    ctx.globalAlpha = 1;
  }

  /** Legend right of the title when it fits there (titleW: the title's width), else inside the
   *  axes, top left, wrapped into rows on a white backing so it never covers the title.
   *  Returns the height it takes inside the axes (0 when beside the title). */
  function legend(ctx, r, series, titleW = 0) {
    ctx.font = FONT;
    const items = series.filter((s) => s.name);
    const widths = items.map((s) => ctx.measureText(s.name).width + 24);
    if (widths.reduce((a, b) => a + b, 0) > r.w - titleW - 8) {
      const rows = [[]]; let used = 0;
      items.forEach((s, i) => {
        if (used + widths[i] > r.w - 12 && rows[rows.length - 1].length) { rows.push([]); used = 0; }
        rows[rows.length - 1].push([s, widths[i]]); used += widths[i];
      });
      const boxW = Math.max(...rows.map((row) => row.reduce((a, [, w]) => a + w, 0))) + 6;
      ctx.fillStyle = "rgba(255,255,255,0.88)"; ctx.fillRect(r.x + 3, r.y + 3, boxW, 14 * rows.length + 4);
      ctx.textAlign = "left"; ctx.textBaseline = "middle";
      rows.forEach((row, k) => {
        let lx = r.x + 6; const y = r.y + 12 + 14 * k;
        for (const [s, w] of row) { swatch(ctx, s, lx, lx + 14, y); ctx.fillStyle = INK; ctx.fillText(s.name, lx + 18, y); lx += w; }
      });
      ctx.setLineDash([]);
      return 14 * rows.length + 6;
    }
    ctx.textAlign = "right"; ctx.textBaseline = "bottom"; ctx.fillStyle = INK;
    let lx = r.x + r.w - 4;
    for (const s of items.reverse()) {
      ctx.fillText(s.name, lx, r.y - 3);
      lx -= ctx.measureText(s.name).width + 4;
      ctx.strokeStyle = s.color; ctx.globalAlpha = s.alpha || 1; ctx.lineWidth = 1.4;
      ctx.setLineDash(s.dash ? [4, 3] : []);
      ctx.beginPath(); ctx.moveTo(lx - 14, r.y - 8); ctx.lineTo(lx, r.y - 8); ctx.stroke();
      ctx.globalAlpha = 1;
      lx -= 20;
    }
    ctx.setLineDash([]);
    return 0;
  }

  /** First index with t[i] >= x (t sorted). */
  function lowerBound(t, x) {
    let lo = 0, hi = t.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (t[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }

  /** axes: [{ title, series: [{ name, color, dash, alpha, t: [], y: [] }], min: [lo, hi] }].
   *  Draws them stacked, sharing the time window [t0, t1]; min is the smallest y range shown.
   *  opts.vlines: [{ t, color, dash, label }] drawn across every axes (label above the first). */
  function stacked(canvas, axes, t0, t1, opts = {}) {
    const { ctx, w, h } = fit(canvas);
    const L = 50, R = 10, T = 18, B = 32, GAP = 28;
    const hAx = (h - T - B - GAP * (axes.length - 1)) / axes.length;
    const xt = niceTicks(t0, t1, 5).ticks;
    axes.forEach((ax, k) => {
      const r = { x: L, y: T + k * (hAx + GAP), w: w - L - R, h: hAx };
      let lo = Infinity, hi = -Infinity;
      for (const s of ax.series) {
        const i0 = lowerBound(s.t, t0), i1 = lowerBound(s.t, t1 + 1e-9);
        for (let i = i0; i < i1; i++) { const v = s.y[i]; if (Number.isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } }
      }
      if (!Number.isFinite(lo)) { lo = ax.min ? ax.min[0] : -1; hi = ax.min ? ax.min[1] : 1; }
      if (ax.min) { lo = Math.min(lo, ax.min[0]); hi = Math.max(hi, ax.min[1]); }
      const nTicks = Math.max(2, Math.min(4, Math.floor(r.h / 26)));  // labels at least ~26 px apart
      const step = niceTicks(lo, hi, nTicks).step;
      lo = Math.floor(lo / step + 1e-9) * step;
      hi = Math.ceil(hi / step - 1e-9) * step;
      if (hi - lo < 1e-12) { lo -= 1; hi += 1; }
      const X = (t) => r.x + ((t - t0) / (t1 - t0)) * r.w, Y = (v) => r.y + r.h - ((v - lo) / (hi - lo)) * r.h;
      frame(ctx, r, xt, niceTicks(lo, hi, nTicks).ticks, X, Y, { title: ax.title, xticks: k === axes.length - 1, xlabel: "t (s)" });
      ctx.save();
      ctx.beginPath(); ctx.rect(r.x, r.y, r.w, r.h); ctx.clip();
      for (const s of ax.series) {
        ctx.strokeStyle = s.color; ctx.globalAlpha = s.alpha || 1; ctx.lineWidth = s.width || 1.4;
        ctx.setLineDash(s.dash ? [5, 3] : []);
        ctx.beginPath();
        let pen = false;
        const i0 = Math.max(0, lowerBound(s.t, t0) - 1), i1 = Math.min(s.t.length, lowerBound(s.t, t1 + 1e-9) + 1);
        for (let i = i0; i < i1; i++) {
          const v = s.y[i];
          if (!Number.isFinite(v)) { pen = false; continue; }
          if (pen) ctx.lineTo(X(s.t[i]), Y(v)); else { ctx.moveTo(X(s.t[i]), Y(v)); pen = true; }
        }
        ctx.stroke();
        ctx.globalAlpha = 1;
      }
      for (const v of opts.vlines || []) {
        if (!(v.t >= t0 && v.t <= t1)) continue;
        const px = Math.round(X(v.t)) + 0.5;
        ctx.strokeStyle = v.color || INK; ctx.lineWidth = v.width || 1; ctx.setLineDash(v.dash ? [4, 3] : []);
        ctx.beginPath(); ctx.moveTo(px, r.y); ctx.lineTo(px, r.y + r.h); ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.restore();
      ctx.font = "bold " + FONT;
      const titleW = ax.title ? ctx.measureText(ax.title).width : 0;
      const inside = legend(ctx, r, ax.series, titleW);
      if (k === 0) {  // line labels in the first axes, below a legend drawn inside it
        ctx.font = FONT; ctx.textBaseline = "top";
        for (const v of opts.vlines || []) {
          if (!v.label || !(v.t >= t0 && v.t <= t1)) continue;
          const px = Math.round(X(v.t)) + 0.5;
          ctx.fillStyle = v.color || INK; ctx.textAlign = px > r.x + r.w - 80 ? "right" : "left";
          ctx.fillText(v.label, px + (ctx.textAlign === "left" ? 3 : -3), r.y + 2 + inside + 13 * (v.row || 0));
        }
      }
    });
  }

  root.SimPlot = { COLORS, FONT, niceTicks, fmt, fit, frame, legend, stacked };
})(typeof self !== "undefined" ? self : this);
