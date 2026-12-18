/* replay.js: the M4 replay page. Plays back test runs exported by scripts/m4_export.py: a front-view
 * schematic duck coloured by the health score of the chosen detector, MATLAB-style time plots of
 * temperature, current and residual, the signals behind each score, and the alarm log.
 * URL parameters (for links and for frame capture): run, t, joint, det, play=1. */
(function () {
  "use strict";
  const P = window.SimPlot, C = P.COLORS;
  const $ = (id) => document.getElementById(id);
  const DET_NAMES = { residual: "Residual", symmetry: "Symmetry", baseline: "Baseline" };
  const CH_NAMES = { current: "current", track: "tracking error", travel: "travel (drop)", speed: "speed",
    thermal: "unexplained heat", load: "leg load (median)" };

  /* Front view, as you face the duck: its left leg is on your right. Unit square, y down. */
  const LEG_Y = { hip_yaw: 0.585, hip_roll: 0.655, hip_pitch: 0.725, knee: 0.815, ankle: 0.9 };
  const SPOTS = {
    mouth: [0.5, 0.085], head_yaw: [0.4, 0.155], head_roll: [0.6, 0.155], head_pitch: [0.5, 0.235],
    neck_pitch: [0.5, 0.315],
  };
  for (const [part, y] of Object.entries(LEG_Y)) { SPOTS["left_" + part] = [0.635, y]; SPOTS["right_" + part] = [0.365, y]; }
  const CHAIN = ["hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle"];

  /* health colour: light grey at 100, through orange at the alarm level (50), to dark red at 0 */
  const STOPS = [[0, [127, 0, 0]], [25, [215, 48, 31]], [50, [252, 141, 89]], [75, [253, 212, 158]], [100, [236, 236, 236]]];
  function healthColor(score) {
    if (score === null || score === undefined) return "#ffffff";
    const s = Math.max(0, Math.min(100, score));
    for (let i = 0; i < STOPS.length - 1; i++) {
      const [a, ca] = STOPS[i], [b, cb] = STOPS[i + 1];
      if (s <= b) { const f = (s - a) / (b - a); return `rgb(${ca.map((v, k) => Math.round(v + (cb[k] - v) * f)).join(",")})`; }
    }
    return "rgb(236,236,236)";
  }

  const state = { meta: null, runs: {}, run: null, k: 0, time: 0, joint: "left_knee", det: "residual",
    playing: false, speed: 30, last: 0, cols: {} };

  /* ---------- data ---------- */
  async function getJSON(url) { const r = await fetch(url); if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); }
  async function loadRun(id) {
    if (!state.runs[id]) {
      const entry = state.meta.runs.find((r) => r.run_id === id) || state.meta.runs[0];
      state.runs[entry.run_id] = await getJSON(entry.file);
      id = entry.run_id;
    }
    state.run = state.runs[id];
    state.cols = {};
    $("run").value = id;
    const end = state.run.t[state.run.t.length - 1];
    $("time").max = String(Math.ceil(end));
    // open on the joint the fault was injected into (overload has none: keep the current joint)
    if (state.run.fault && SPOTS[state.run.fault.joint]) state.joint = state.run.fault.joint;
    // symmetry runs on walking and squats only: elsewhere it has nothing to colour by
    const symOption = $("detector").querySelector('option[value="symmetry"]');
    symOption.disabled = state.run.symmetry_on === false;
    if (symOption.disabled && state.det === "symmetry") { state.det = "residual"; $("detector").value = "residual"; }
    renderInfo(); renderLog();
    // a run that ended in a fall opens 10 s before it: at the fall itself every joint alarms
    const last = state.run.fell_at_s ? Math.max(0, state.run.fell_at_s - 10) : end;
    setTime(Math.min(state.time, last));
  }
  function jointIndex(name) { return state.run.joints.indexOf(name); }
  /* one joint's column of a [time][joint] array, cached per run */
  function col(key, arr, j) {
    const id = key + "|" + j;
    if (!state.cols[id]) state.cols[id] = arr.map((row) => row[j]);
    return state.cols[id];
  }
  function indexAt(t) {
    const ts = state.run.t; let lo = 0, hi = ts.length - 1;
    if (t < ts[0]) return -1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (ts[m] <= t) lo = m; else hi = m - 1; }
    return lo;
  }
  function mirror(name) {
    if (name.startsWith("left_")) return "right_" + name.slice(5);
    if (name.startsWith("right_")) return "left_" + name.slice(6);
    return null;
  }
  const pretty = (s) => s.replace(/_/g, " ");

  /* ---------- time ---------- */
  function setTime(t) {
    const end = state.run.t[state.run.t.length - 1];
    state.time = Math.max(0, Math.min(end, t));
    state.k = indexAt(state.time);
    $("time").value = String(Math.round(state.time));
    $("clock").textContent = `t = ${Math.round(state.time)} s / ${Math.round(end)} s`;
    draw();
  }
  function tick(now) {
    if (!state.playing) return;
    const dt = Math.min(0.1, (now - state.last) / 1000); state.last = now;
    const end = state.run.t[state.run.t.length - 1];
    setTime(state.time + dt * state.speed);
    if (state.time >= end) { setPlaying(false); return; }
    requestAnimationFrame(tick);
  }
  function setPlaying(on) {
    const end = state.run.t[state.run.t.length - 1];
    if (on && state.time >= end) setTime(0);
    state.playing = on; $("play").textContent = on ? "Pause" : "Play"; $("play").classList.toggle("on", on);
    if (on) { state.last = performance.now(); requestAnimationFrame(tick); }
  }

  /* ---------- drawing ---------- */
  function draw() { drawDuck(); drawPlots(); renderReadout(); markLog(); }

  let duckGeom = null;
  function drawDuck() {
    const canvas = $("duck").querySelector("canvas");
    const { ctx, w, h } = P.fit(canvas);
    const run = state.run, k = state.k, det = run.detectors[state.det];
    const barW = 58, side = Math.min(w - barW - 16, h - 28) , ox = (w - barW - side) / 2, oy = 22;
    const at = ([x, y]) => [ox + x * side, oy + y * side];
    const r = Math.max(7, side * 0.032);
    duckGeom = { at, r };
    ctx.font = P.FONT; ctx.fillStyle = "#262626"; ctx.textAlign = "left"; ctx.textBaseline = "top";
    ctx.font = "bold " + P.FONT;
    ctx.fillText(`Health score, ${DET_NAMES[state.det]} detector`, 8, 4);
    ctx.font = P.FONT;
    // body: head, neck, trunk, legs (sticks), feet
    ctx.strokeStyle = "#7a7a7a"; ctx.fillStyle = "#f7f7f7"; ctx.lineWidth = 1.5;
    const box = (x0, y0, x1, y1, rad) => { const [a, b] = at([x0, y0]), [c, d] = at([x1, y1]); ctx.beginPath(); ctx.roundRect(a, b, c - a, d - b, rad); ctx.fill(); ctx.stroke(); };
    box(0.33, 0.04, 0.67, 0.2, 10);                          // head
    box(0.44, 0.2, 0.56, 0.33, 4);                           // neck
    box(0.24, 0.34, 0.76, 0.55, 12);                         // trunk
    for (const side_ of ["left_", "right_"]) {
      ctx.beginPath(); let [x, y] = at([SPOTS[side_ + "hip_yaw"][0], 0.55]); ctx.moveTo(x, y);
      for (const p of CHAIN) { [x, y] = at(SPOTS[side_ + p]); ctx.lineTo(x, y); }
      const [fx, fy] = at([SPOTS[side_ + "ankle"][0], 0.955]); ctx.lineTo(fx, fy); ctx.lineWidth = 3; ctx.stroke(); ctx.lineWidth = 1.5;
      const [a] = at([SPOTS[side_ + "ankle"][0] - 0.08, 0]), [b] = at([SPOTS[side_ + "ankle"][0] + 0.08, 0]);
      ctx.beginPath(); ctx.moveTo(a, fy); ctx.lineTo(b, fy); ctx.lineWidth = 4; ctx.stroke(); ctx.lineWidth = 1.5;
      ctx.fillStyle = "#5f5f5f"; ctx.textAlign = "center";
      ctx.fillText(side_ === "left_" ? "Left" : "Right", (a + b) / 2, fy + 5); ctx.fillStyle = "#f7f7f7";
    }
    // joints
    for (const name of run.joints) {
      const j = jointIndex(name), [x, y] = at(SPOTS[name]);
      const score = k >= 0 ? det.score[k][j] : null, alarm = k >= 0 && det.alarm[k][j] === 1;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI);
      ctx.fillStyle = healthColor(score); ctx.fill();
      ctx.lineWidth = alarm ? 3 : 1; ctx.strokeStyle = alarm ? "#a00000" : "#5f5f5f"; ctx.stroke();
      if (alarm) { ctx.fillStyle = "#ffffff"; ctx.font = "bold " + P.FONT; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("!", x, y + 0.5); ctx.font = P.FONT; }
      if (name === state.joint) { ctx.beginPath(); ctx.arc(x, y, r + 4, 0, 2 * Math.PI); ctx.lineWidth = 2; ctx.strokeStyle = "#0072BD"; ctx.stroke(); }
    }
    // selected joint label
    const [sx, sy] = at(SPOTS[state.joint]);
    ctx.fillStyle = "#0072BD"; ctx.textBaseline = "middle"; ctx.font = "bold " + P.FONT;
    const leftSide = sx < ox + side / 2; ctx.textAlign = leftSide ? "right" : "left";
    ctx.fillText(pretty(state.joint), sx + (leftSide ? -(r + 8) : r + 8), sy); ctx.font = P.FONT;
    // colour bar
    const bx = w - barW + 4, by = oy + 10, bh = Math.max(60, Math.min(side * 0.7, h - by - 30)), bw = 12;
    for (let i = 0; i < bh; i++) { ctx.fillStyle = healthColor(100 * (1 - i / bh)); ctx.fillRect(bx, by + i, bw, 1.5); }
    ctx.strokeStyle = "#262626"; ctx.lineWidth = 1; ctx.strokeRect(bx + 0.5, by + 0.5, bw, bh);
    ctx.fillStyle = "#262626"; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    for (const v of [100, 50, 0]) { const yy = by + bh * (1 - v / 100); ctx.fillText(String(v), bx + bw + 4, yy); }
    ctx.fillText("alarm", bx + bw + 4, by + bh / 2 + 12);
    ctx.textBaseline = "top"; ctx.fillText("score", bx - 2, by + bh + 6);
  }

  function drawPlots() {
    const run = state.run, j = jointIndex(state.joint), m = mirror(state.joint), mj = m ? jointIndex(m) : -1;
    const n = state.k + 1, t = run.t.slice(0, Math.max(0, n));
    const cut = (a) => a.slice(0, Math.max(0, n));
    const end = run.t[run.t.length - 1];
    const temp = [{ name: pretty(state.joint), color: C[0], t, y: cut(col("temp", run.seen.temp_c, j)) }];
    if (mj >= 0) temp.push({ name: pretty(m), color: C[1], t, y: cut(col("temp", run.seen.temp_c, mj)) });
    temp.push({ name: "true (simulation only)", color: "#7f7f7f", dash: true, width: 1, t, y: cut(col("true", run.true_temp_c, j)) });
    const hiT = Math.max(...temp[0].y.filter(Number.isFinite), 0);
    if (hiT > 50) temp.push({ name: "60 degC alarm", color: "#A2142F", dash: true, width: 1, t: [0, end], y: [state.meta.baseline_alarm_c, state.meta.baseline_alarm_c] });
    const cur = [{ name: pretty(state.joint), color: C[0], t, y: cut(col("cur", run.seen.current_ma, j)) }];
    if (mj >= 0) cur.push({ name: pretty(m), color: C[1], t, y: cut(col("cur", run.seen.current_ma, mj)) });
    const order = ["current", "track", "travel", "speed", "thermal", "load"];
    const res = order.map((c, i) => ({ name: c, color: C[[0, 1, 4, 5, 3, 6][i]], t, y: cut(col("res" + c, run.residual_levels[c], j)) }));
    res.push({ name: "", color: "#262626", dash: true, width: 1, t: [0, end], y: [1, 1] });
    const vlines = [{ t: state.meta.warmup_s, color: "#7f7f7f", dash: true, label: "warm-up ends" }];
    if (run.fault) vlines.push({ t: run.fault.onset_s, color: "#A2142F", dash: true, label: "fault starts (truth)", row: 1 });
    if (run.fell_at_s) vlines.push({ t: run.fell_at_s, color: "#262626", label: "fell", row: 2 });
    vlines.push({ t: state.time, color: "#0072BD", width: 1.5 });
    P.stacked($("plots").querySelector("canvas"), [
      { title: "Temperature as read [degC]", series: temp, min: [30, 40] },
      { title: "Supply current, 1 s mean [mA]", series: cur, min: [0, 50] },
      { title: `Residual level of ${pretty(state.joint)} [1 = alarm threshold]`, series: res, min: [0, 1.5] },
    ], 0, end, { vlines });
  }

  function fmtTtl(s) {
    if (s === null || s === undefined) return "\u2013";
    if (s < 0) return "not at this heat";
    if (s > 3600) return "> 1 h";
    return s >= 600 ? `${Math.round(s / 60)} min` : `${Math.round(s)} s`;
  }
  function renderReadout() {
    const run = state.run, k = state.k, j = jointIndex(state.joint), labels = state.meta.labels;
    const rows = ["residual", "symmetry", "baseline"].map((d) => {
      const o = run.detectors[d];
      if (d === "symmetry" && run.symmetry_on === false)
        return `<tr><td>${DET_NAMES[d]}</td><td colspan="4" class="off">off in this scenario (walking and squats only)</td></tr>`;
      if (k < 0) return `<tr><td>${DET_NAMES[d]}</td><td class="num">\u2013</td><td></td><td></td><td class="num"></td></tr>`;
      const alarm = o.alarm[k][j] === 1, lab = labels[o.likely_fault[k][j]] || "";
      const ttl = d === "symmetry" ? run.detectors.baseline.ttl_s[k][j] : o.ttl_s[k][j];
      return `<tr class="${alarm ? "alarm" : ""}"><td>${DET_NAMES[d]}</td><td class="num">${o.score[k][j]}</td>` +
        `<td>${alarm ? pretty(lab) : "\u2013"}</td><td class="num">${alarm ? Math.round(100 * o.confidence[k][j]) + " %" : "\u2013"}</td>` +
        `<td class="num">${fmtTtl(ttl)}</td></tr>`;
    }).join("");
    let behind = "";
    if (k >= 0) {
      const lv = Object.keys(CH_NAMES).map((c) => [c, run.residual_levels[c][k][j]]).filter(([, v]) => v !== null)
        .sort((a, b) => b[1] - a[1]).slice(0, 3).map(([c, v]) => `${CH_NAMES[c]} <b>${P.fmt(v, 1)}</b>`).join(", ");
      const sym = run.symmetry_level[k][j];
      behind = `<div class="behind">Behind the scores at t = ${Math.round(run.t[k])} s:<br>` +
        `Residual, largest levels: ${lv} (1 = threshold)<br>` +
        `Symmetry level: <b>${sym === null ? (run.symmetry_on === false ? "\u2013 (off in this scenario)" : "\u2013 (no left/right pair)") : P.fmt(sym, 1)}</b><br>` +
        `Read: <b>${run.seen.temp_c[k][j]} degC</b>, <b>${run.seen.current_ma[k][j]} mA</b></div>`;
    } else behind = `<div class="behind">No window yet.</div>`;
    $("readout").innerHTML = `<h3>${pretty(state.joint)}</h3><table class="det"><tr><th>Detector</th><th>Score</th>` +
      `<th>Likely fault</th><th>Conf.</th><th>To 70 degC</th></tr>${rows}</table>${behind}`;
  }

  function renderInfo() {
    const run = state.run, f = run.fault;
    const truth = f ? `${pretty(f.kind)} on ${f.joint ? pretty(f.joint) : "the trunk"}, ${f.severity} ${f.unit}, from ${f.onset_s} s` : "none (healthy run)";
    const first = {};
    for (const a of run.alarms) if (a.after_onset && !(a.detector in first)) first[a.detector] = a;
    const caught = ["residual", "symmetry", "baseline"].map((d) => {
      const a = first[d];
      if (d === "symmetry" && run.symmetry_on === false) return `${DET_NAMES[d]}: off in this scenario`;
      if (!f) return `${DET_NAMES[d]}: ${run.alarms.filter((x) => x.detector === d).length} false alarms`;
      return a ? `${DET_NAMES[d]}: ${Math.round(a.t - f.onset_s)} s after onset, on ${pretty(a.score_joint)} (${pretty(a.label)})` : `${DET_NAMES[d]}: no alarm`;
    }).join("<br>");
    $("info").innerHTML = `<h3>${run.title}</h3><div class="behind">Run <b>${run.run_id}</b>, ${run.scenario}, room ${run.ambient_c} degC` +
      `${run.fell_at_s ? `, <b>fell at ${Math.round(run.fell_at_s)} s</b> (the run stops there)` : ""}.<br>` +
      `<span class="truth">Injected (simulation truth, hidden from the detectors): ${truth}.</span><br>${caught}</div>`;
    $("status").innerHTML = `<span>Test split, ${run.scenario.replace("_", " ")}; detectors calibrated on the tuning split only.</span>` +
      `<span>No alarms in the first ${state.meta.warmup_s} s (warm-up).</span><small>Data: scripts/m4_export.py</small>`;
  }

  function renderLog() {
    const run = state.run, f = run.fault, ol = $("alarms");
    ol.innerHTML = "";
    for (const a of run.alarms) {
      const li = document.createElement("li");
      const fa = !a.after_onset;
      li.className = fa ? "fa alarm" : "alarm"; li.dataset.t = a.t;
      const lv = Object.entries(a.levels).sort((x, y) => y[1] - x[1]).slice(0, 2)
        .map(([c, v]) => c === "temp_c" ? `${v} degC` : `${CH_NAMES[c] || c} ${P.fmt(v, 1)}`).join(", ");
      li.innerHTML = `<b>${Math.round(a.t)} s</b> ${DET_NAMES[a.detector]}: ${pretty(a.score_joint)}, ${pretty(a.label)}` +
        ` (${Math.round(100 * a.confidence)} %)<span class="tag">${fa ? (f ? "before onset: false alarm" : "false alarm") : `+${Math.round(a.t - f.onset_s)} s`}</span>` +
        `<br><span class="truth">${lv}</span>`;
      li.addEventListener("click", () => { state.joint = a.score_joint; setPlaying(false); setTime(a.t + 20); });
      ol.appendChild(li);
    }
    if (!run.alarms.length) ol.innerHTML = `<li>No alarm in this run.</li>`;
  }
  function markLog() {
    let shown = 0;
    for (const li of $("alarms").children) {
      if (!li.dataset.t) continue;
      const future = Number(li.dataset.t) > state.time; li.classList.toggle("future", future); if (!future) shown++;
    }
    $("logcount").textContent = `${shown} of ${state.run.alarms.length} so far`;
  }

  /* ---------- input ---------- */
  function pick(ev) {
    if (!duckGeom) return;
    const rect = ev.target.getBoundingClientRect(), x = ev.clientX - rect.left, y = ev.clientY - rect.top;
    let best = null, bestD = Infinity;
    for (const name of state.run.joints) { const [px, py] = duckGeom.at(SPOTS[name]); const d = Math.hypot(px - x, py - y); if (d < bestD) { bestD = d; best = name; } }
    if (best && bestD < duckGeom.r * 3) { state.joint = best; draw(); }
  }

  async function start() {
    state.meta = await getJSON("data/index.json");
    const q = new URLSearchParams(location.search);
    for (const r of state.meta.runs) { const o = document.createElement("option"); o.value = r.run_id; o.textContent = r.title; $("run").appendChild(o); }
    if (q.get("det") in DET_NAMES) state.det = q.get("det");
    $("detector").value = state.det;
    $("run").addEventListener("change", (e) => { state.time = 1e9; loadRun(e.target.value); });
    $("detector").addEventListener("change", (e) => { state.det = e.target.value; draw(); });
    $("play").addEventListener("click", () => setPlaying(!state.playing));
    $("speed").addEventListener("change", (e) => { state.speed = Number(e.target.value); });
    $("time").addEventListener("input", (e) => { setPlaying(false); setTime(Number(e.target.value)); });
    $("duck").querySelector("canvas").addEventListener("click", pick);
    window.addEventListener("keydown", (e) => {
      if (e.target.tagName === "SELECT" || e.target.tagName === "INPUT") return;
      if (e.code === "Space") { e.preventDefault(); setPlaying(!state.playing); }
      if (e.code === "ArrowRight") setTime(state.time + 10);
      if (e.code === "ArrowLeft") setTime(state.time - 10);
    });
    new ResizeObserver(() => state.run && draw()).observe($("main"));
    state.time = q.has("t") ? Number(q.get("t")) : 1e9;
    await loadRun(q.get("run") || state.meta.runs[0].run_id);
    if (q.get("joint") && SPOTS[q.get("joint")]) { state.joint = q.get("joint"); draw(); }
    if (q.get("play") === "1") setPlaying(true);
    window.replayReady = true;
  }

  /* hooks for scripted frame capture (scripts/m5_video.py) */
  window.replay = {
    setTime, setPlaying, load: (id) => loadRun(id),
    select: (name) => { if (SPOTS[name]) { state.joint = name; draw(); } },
    setDetector: (d) => { state.det = d; $("detector").value = d; draw(); },
    state: () => ({ run: state.run && state.run.run_id, time: state.time, joint: state.joint, det: state.det }),
  };
  start().catch((err) => { $("status").textContent = `Could not load the runs: ${err.message}`; console.error(err); });
})();
