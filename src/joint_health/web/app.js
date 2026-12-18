/* app.js: the live page. One simulation runs in the local Python server; this page shows it,
 * drives it and records it. Protocol: see joint_health/live/server.py. */
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const fmt = SimPlot.fmt, COL = SimPlot.COLORS;
  const CAP_S = 300; // seconds of a run kept in the page, for plots and CSV
  const PAIRS = ["hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle"];
  const STAR = ["estimate", "project placeholder", "no data"];

  function el(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "text") e.textContent = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(k));
    return e;
  }

  const app = {
    ws: null, link: "connecting", init: null, status: null, stats: null, rt: 1, speed: 1, paused: false,
    run: null, runs: [], nextRun: 1, joint: "knee", window: 10, heatMax: 1,
    events: [], settingsDraft: {}, faultsDraft: [], cmdDraft: { vx: 0, vy: 0, wz: 0 },
    gamepad: { last: [0, 0, 0], sent: 0, id: null }, dirty: true,
  };

  // ---- runs ---------------------------------------------------------------------------------
  function newRun() {
    const s = app.init ? app.init.settings : {};
    return { id: app.nextRun++, cols: { t: [] }, n: 0, settings: { ...s }, faults: app.init ? app.init.faults.slice() : [],
      started: new Date(), label: modeLabel(s.mode), sequence: null, fell: false };
  }
  function modeLabel(mode) {
    const m = app.init && app.init.params.find((p) => p.id === "mode");
    const o = m && m.options.find((x) => x[0] === mode);
    return o ? o[1] : mode || "";
  }
  function pushRows(rows) {
    const run = app.run;
    for (const row of rows) {
      for (const [k, v] of Object.entries(row)) {
        let c = run.cols[k];
        if (!c) { c = run.cols[k] = new Array(run.n).fill(NaN); }
        c.push(v === null ? NaN : v);
      }
      run.n++;
      for (const c of Object.values(run.cols)) if (c.length < run.n) c.push(NaN);
    }
    const t = run.cols.t;
    if (t.length && t[t.length - 1] - t[0] > CAP_S * 1.2) {
      const cut = t.findIndex((x) => x > t[t.length - 1] - CAP_S);
      for (const k of Object.keys(run.cols)) run.cols[k].splice(0, cut);
      run.n -= cut;
    }
  }
  function closeRun() {
    const run = app.run;
    if (!run || run.n < 50) return; // under 1 s: not worth a slot
    run.summary = summarise(run);
    app.runs.unshift(run);
    while (app.runs.length > 3) app.runs.pop();
    renderRuns();
  }
  function summarise(run) {
    const c = run.cols, t = c.t, legs = app.init.legs;
    const mean = (a) => { let s = 0, n = 0; for (const v of a) if (Number.isFinite(v)) { s += v; n++; } return n ? s / n : NaN; };
    const legCu = t.map((_, i) => legs.reduce((s, j) => s + (c["cu_" + j][i] || 0), 0));
    return { duration: t.length ? t[t.length - 1] - t[0] : 0, legCopper: mean(legCu), speed: mean(c.v_fwd || []),
      yaw: mean(c.yaw_rate || []), maxTilt: Math.max(...(c.tilt || [0]).filter(Number.isFinite)) };
  }

  // ---- link ---------------------------------------------------------------------------------
  function connect() {
    const ws = new WebSocket(`ws://${location.host}/ws`);
    app.ws = ws; setLink("connecting");
    ws.onopen = () => setLink("connected");
    ws.onclose = () => { setLink("disconnected"); setTimeout(connect, 1500); };
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "init") onInit(m);
      else if (m.type === "rows") onRows(m);
      else if (m.type === "msg") addEvents([{ t: app.status ? app.status.t : 0, level: "warn", text: m.text }]);
    };
  }
  function send(m) {
    if (app.ws && app.ws.readyState === 1) app.ws.send(JSON.stringify(m));
    else addEvents([{ t: 0, level: "warn", text: "not connected: command not sent" }]);
  }
  function setLink(s) { app.link = s; const p = $("#link"); if (p) { p.textContent = s; p.className = "pill " + s; } }

  function onInit(m) {
    const first = !app.init;
    if (!first) closeRun();
    m.trunkBody = m.bodies.findIndex((b) => b.name === "trunk_base");
    m.weightN = m.status.total_mass_kg * 9.81;
    const feet = new Set(m.schematic.feet);
    m.schematic.boxes.forEach((b) => (b.foot = feet.has(b.name)));
    app.init = m; app.status = m.status; app.stats = null; app.lastRow = null; app.paused = m.paused; app.speed = m.speed;
    app.settingsDraft = { ...m.settings };
    app.faultsDraft = m.faults.map((f) => ({ ...f }));
    app.appliedFaults = null;
    app.run = newRun();
    if (first) { buildUI(); m.events.forEach((e) => app.events.push(e)); }
    view.setInit(m);
    renderAll();
  }
  function onRows(m) {
    if (!app.init) return;
    pushRows(m.rows);
    app.status = m.status; app.rt = m.rt; app.paused = m.paused; app.speed = m.speed;
    if (m.stats) app.stats = m.stats;
    if (m.status.fallen) app.run.fell = true;
    if (m.status.sequence) app.run.sequence = m.status.sequence.label;
    const last = m.rows[m.rows.length - 1];
    if (last) app.lastRow = last;
    const heat = {};
    if (last) app.init.joints.forEach((j) => (heat[j] = last["cu1_" + j]));
    view.setPose(m.pose, last ? heat : null, m.status.fallen);
    if (m.events.length) addEvents(m.events);
    app.dirty = true;
  }

  // ---- UI -----------------------------------------------------------------------------------
  let view, plotCanvas;

  function buildUI() {
    const init = app.init;
    // toolbar
    const tb = $("#toolbar");
    const speedSel = el("select", { id: "speed", title: "Simulation speed", onchange: (e) => send({ type: "speed", value: Number(e.target.value) }) },
      init.speeds.map((s) => el("option", { value: s, text: `${s}\u00d7` })));
    const winSel = el("select", { id: "window", title: "Time shown in the plots", onchange: (e) => { app.window = Number(e.target.value); app.dirty = true; } },
      [10, 30, 60].map((s) => el("option", { value: s, text: `${s} s` })));
    const jointSel = el("select", { id: "joint", title: "Joint shown in the heat, torque and temperature plots", onchange: (e) => setJoint(e.target.value) },
      PAIRS.map((p) => el("option", { value: p, text: `${p.replace("_", " ")}, left and right` })),
      init.joints.filter((j) => !/^(left|right)_/.test(j)).map((j) => el("option", { value: j, text: j.replace("_", " ") })));
    const heatSel = el("select", { title: "Top of the heat colour scale", onchange: (e) => { app.heatMax = Number(e.target.value); view.setHeatMax(app.heatMax); app.dirty = true; } },
      [0.5, 1, 2, 5].map((s) => el("option", { value: s, text: `${s} W`, selected: s === 1 })));
    tb.append(
      el("button", { id: "run", title: "Run or pause the simulation", onclick: () => send({ type: "pause", value: !app.paused }) }, "Pause"),
      el("button", { title: "Start the run again from the home pose (the run so far is recorded)", onclick: () => send({ type: "reset" }) }, "Reset"),
      el("label", {}, "Speed", speedSel), el("span", { class: "sep" }),
      el("label", {}, "Window", winSel), el("label", {}, "Joint", jointSel), el("span", { class: "sep" }),
      el("label", {}, "View", ...view_buttons()), el("label", {}, "Heat scale", heatSel), el("span", { class: "sep" }),
      el("button", { title: "Save this run as CSV", onclick: () => exportCsv(app.run) }, "Export CSV"),
      el("button", { title: "Save the run settings, the scenario and the command as JSON", onclick: exportSetup }, "Export setup"),
      el("button", { title: "Load a setup JSON and reset with it", onclick: () => $("#importFile").click() }, "Import setup"),
      el("input", { id: "importFile", type: "file", accept: ".json,application/json", hidden: true, onchange: importSetup }),
      el("span", { class: "grow" }),
      el("button", { id: "stop", class: "stop", title: "Zero the command (Space). On the gantry: pause.", onclick: () => send({ type: "stop" }) }, "STOP"),
      el("span", { id: "link", class: "pill" }, app.link));
    setLink(app.link);

    // panel
    const panel = $("#panel");
    panel.append(
      el("fieldset", { id: "fs-operator" }, el("legend", {}, "Operator"), el("div", { id: "cmdRows" }),
        el("p", { class: "note" }, "Keys as in upstream infer_policy.py: ", el("kbd", {}, "\u2191"), " ", el("kbd", {}, "\u2193"), " forward/back, ",
          el("kbd", {}, "\u2190"), " ", el("kbd", {}, "\u2192"), " sideways, ", el("kbd", {}, "A"), " ", el("kbd", {}, "E"), " turn, ",
          el("kbd", {}, "Space"), " stop. The command holds until changed."),
        el("p", { id: "gamepad", class: "note" }, "Gamepad: none connected"),
        el("p", { id: "gantryNote", class: "note", hidden: true }, "On the gantry the trunk is held; there is no velocity command.")),
      el("fieldset", {}, el("legend", {}, "Test sequences"), el("div", { class: "row buttons", id: "seqButtons" }),
        el("p", { id: "seqState", class: "note" }, "Each sequence starts with a reset. Commands are GATE 1's: walk 0.3 m/s, turn 1.0 rad/s.")),
      el("fieldset", {}, el("legend", {}, "Scenario: faults"), el("div", { id: "faultRows" }),
        el("div", { class: "row buttons" },
          el("button", { onclick: () => addFault("friction") }, "+ Friction"), el("button", { onclick: () => addFault("mass") }, "+ Mass"),
          el("button", { onclick: applyFaults, title: "Send the rows to the simulation; times count from the last reset" }, "Apply"),
          el("button", { onclick: () => { app.faultsDraft = []; renderFaults(); } }, "Clear")),
        el("p", { id: "faultNote", class: "note" })),
      el("fieldset", {}, el("legend", {}, "Run settings (take effect at reset)"), el("div", { id: "setRows" }),
        el("div", { class: "row buttons" },
          el("button", { onclick: () => send({ type: "reset", settings: app.settingsDraft }) }, "Reset with these settings"),
          el("button", { onclick: () => { app.settingsDraft = defaults(); renderSettings(); } }, "Defaults"))),
      el("fieldset", {}, el("legend", {}, "Fixed parameters"), el("div", { id: "fixedRows" })),
      el("fieldset", {}, el("legend", {}, "Recorded runs (last 3)"), el("div", { id: "runList" })),
      el("fieldset", {}, el("legend", {}, "Events"), el("ol", { id: "events", class: "events" })));

    init.sequences.forEach((s) => $("#seqButtons").append(el("button", { "data-seq": s.id, title: `${s.label}, starts with a reset`, onclick: () => send({ type: "sequence", name: s.id }) }, s.label)));
    renderFixed();

    view = SimSchematic();
    $("#joint").value = app.joint;
    plotCanvas = $("#plots canvas");
    if (window.ResizeObserver) new ResizeObserver(() => (app.dirty = true)).observe(plotCanvas);
    document.addEventListener("keydown", onKey);
    $("#tab-interactive").onclick = () => showTab("interactive");
    $("#tab-report").onclick = () => showTab("report");
    requestAnimationFrame(frame);
  }

  function view_buttons() {
    return ["3D", "Front", "Side", "Top"].map((v) => el("button", { onclick: () => view.setView(v) }, v));
  }
  function SimSchematic() {
    const s = Schematic($("#anim canvas"), {
      onPick: (name) => setJoint(name.replace(/^(left|right)_/, "")),
      footForce: () => { const c = app.run.cols; const n = c.t.length; return n ? [c.foot_l[n - 1], c.foot_r[n - 1]] : [0, 0]; },
    });
    s.setSelected("left_knee");
    return s;
  }
  function setJoint(j) {
    app.joint = j; $("#joint").value = j;
    view.setSelected(PAIRS.includes(j) ? "left_" + j : j);
    app.dirty = true;
  }

  // ---- parameter rows -----------------------------------------------------------------------
  function srcCell(source) {
    const star = STAR.some((s) => source.toLowerCase().startsWith(s));
    return el("span", { class: "src" + (star ? " est" : ""), title: source }, (star ? "* " : "") + source);
  }
  function defaults() { const d = {}; app.init.params.forEach((p) => { if (p.kind !== "fixed") d[p.id] = defaultOf(p); }); return d; }
  function defaultOf(p) { return app.init.defaults[p.id] ?? p.value; }  // the server's defaults; p.value is the current setting

  /** One typed-value + slider row. get/set read and write the draft; onCommit fires on a valid change. */
  function numberRow(p, get, set, onCommit, extra = {}) {
    const row = el("div", { class: "prow", id: "p-" + p.id });
    const input = el("input", { type: "text", inputmode: "decimal", "aria-label": p.label });
    const slider = el("input", { type: "range", step: "any", "aria-label": p.label + " slider" });
    const lo = el("span", { class: "lim" }), hi = el("span", { class: "lim" }), why = el("div", { class: "why" });
    const physMin = p.min ?? -Infinity, physMax = p.max ?? Infinity;
    const rec = p.rec || [p.min, p.max];
    function show(v) {
      input.value = fmt(v, p.digits);
      const a = Math.min(rec[0], v), b = Math.max(rec[1], v);
      slider.min = a; slider.max = b; slider.value = v; lo.textContent = fmt(a, p.digits); hi.textContent = fmt(b, p.digits);
    }
    function commit(raw, fromSlider) {
      let v = Number(String(raw).replace(",", "."));
      row.classList.remove("amber", "red"); why.textContent = "";
      if (!Number.isFinite(v)) { show(get()); return; }
      if (p.digits === 0) v = Math.round(v);
      if (v < physMin || v > physMax) {
        const c = Math.min(physMax, Math.max(physMin, v));
        row.classList.add("red");
        why.textContent = `${fmt(v, p.digits)} ${p.unit || ""} set to ${fmt(c, p.digits)}: ${p.lim_note || "outside the physical limit"}`;
        v = c;
      } else if (p.rec && (v < p.rec[0] || v > p.rec[1])) {
        row.classList.add("amber");
        why.textContent = `${fmt(v, p.digits)} ${p.unit || ""} outside the recommended ${p.rec[0]} to ${p.rec[1]}: ${p.rec_note || ""}`;
      }
      set(v); show(v);
      if (!fromSlider || extra.live) onCommit(v);
    }
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") commit(input.value); });
    input.addEventListener("blur", () => commit(input.value));
    slider.addEventListener("input", () => { input.value = fmt(Number(slider.value), p.digits); if (extra.live) throttle(p.id, () => commit(slider.value, true)); });
    slider.addEventListener("change", () => commit(slider.value));
    row.append(
      el("div", { class: "ptop" }, el("label", { title: p.source }, p.label), input, el("span", { class: "unit" }, p.unit || ""),
        el("button", { class: "rst", title: "Back to the default", onclick: () => commit(extra.def ?? defaultOf(p)) }, "\u21ba")),
      el("div", { class: "pbot" }, lo, slider, hi, srcCell(p.source)), why);
    row.refresh = () => { if (document.activeElement !== input && document.activeElement !== slider) show(get()); };
    row.refresh();
    return row;
  }
  const throttles = {};
  function throttle(id, f) { const now = performance.now(); if (!throttles[id] || now - throttles[id] > 100) { throttles[id] = now; f(); } }

  function renderSettings() {
    const box = $("#setRows"); box.textContent = "";
    for (const p of app.init.params.filter((q) => q.kind !== "fixed")) {
      if (p.kind === "select") {
        box.append(el("div", { class: "prow" }, el("div", { class: "ptop" }, el("label", { title: p.source }, p.label),
          el("select", { onchange: (e) => (app.settingsDraft[p.id] = e.target.value) },
            p.options.map(([v, t]) => el("option", { value: v, text: t, selected: app.settingsDraft[p.id] === v })))),
          el("div", { class: "pbot" }, srcCell(p.source))));
      } else if (p.kind === "bool") {
        box.append(el("div", { class: "prow" }, el("div", { class: "ptop" }, el("label", { title: p.source }, p.label),
          el("input", { type: "checkbox", checked: !!app.settingsDraft[p.id], onchange: (e) => (app.settingsDraft[p.id] = e.target.checked) })),
          el("div", { class: "pbot" }, srcCell(p.source))));
      } else {
        box.append(numberRow(p, () => app.settingsDraft[p.id], (v) => (app.settingsDraft[p.id] = v), () => {}));
      }
    }
  }
  function renderFixed() {
    const box = $("#fixedRows"); box.textContent = "";
    const groups = {};
    app.init.params.filter((p) => p.kind === "fixed").forEach((p) => (groups[p.group] = groups[p.group] || []).push(p));
    for (const [g, rows] of Object.entries(groups)) {
      box.append(el("details", {}, el("summary", {}, `${g} (${rows.length})`),
        el("table", { class: "fixed" }, rows.map((p) => el("tr", { title: (p.note ? p.note + "\n" : "") + p.source },
          el("td", {}, p.label), el("td", { class: "num" }, fmtFixed(p.value, p.digits)), el("td", { class: "unit" }, p.unit || ""),
          el("td", { class: "srccell" }, srcCell(p.source)))))));
    }
  }
  function fmtFixed(v, d) { return Math.abs(v) > 0 && (Math.abs(v) < 1e-3 || Math.abs(v) >= 1e5) ? v.toExponential(3) : fmt(v, d > 4 ? 4 : d); }

  function renderCommands() {
    const box = $("#cmdRows");
    if (!box.children.length) {
      app.init.commands.forEach((c) => {
        const p = { ...c, lim_note: `limited to the trained range ${c.min} to ${c.max} ${c.unit} (infer_policy.py)` };
        box.append(numberRow(p, () => app.cmdDraft[c.id], (v) => (app.cmdDraft[c.id] = v),
          () => send({ type: "input", ...app.cmdDraft }), { live: true, def: 0 }));
      });
    }
    const gantry = app.init.settings.mode !== "policy";
    $("#fs-operator").classList.toggle("disabled", gantry);
    box.querySelectorAll("input,button").forEach((i) => (i.disabled = gantry));
    $("#gantryNote").hidden = !gantry;
    document.querySelectorAll("#seqButtons button").forEach((b) => (b.disabled = gantry));
  }
  function syncCommand() {
    if (!app.status) return;
    const [vx, vy, wz] = app.status.command;
    app.cmdDraft = { vx, vy, wz };
    $("#cmdRows").querySelectorAll(".prow").forEach((r) => r.refresh && r.refresh());
  }

  // ---- faults -------------------------------------------------------------------------------
  function addFault(kind) {
    const k = app.init.fault_kinds[kind];
    app.faultsDraft.push({ kind, joint: kind === "friction" ? "left_knee" : null, value: k.value, start: 0, duration: 0 });
    renderFaults();
  }
  function applyFaults() {
    send({ type: "faults", rows: app.faultsDraft });
    app.appliedFaults = app.faultsDraft.map((f) => ({ ...f }));
    renderFaultNote();
  }
  function renderFaults() {
    const box = $("#faultRows"); box.textContent = "";
    if (!app.faultsDraft.length) box.append(el("p", { class: "note" }, "No faults. Add a row: friction on one joint (factor on every BAM friction term) or a mass on the trunk."));
    const active = (app.status && app.status.friction_scale) || {};
    app.faultsDraft.forEach((f, i) => {
      const k = app.init.fault_kinds[f.kind];
      const why = el("div", { class: "why" });
      const block = el("div", { class: "fault" });
      const num = (key, min, title, digits) => el("input", { type: "text", inputmode: "decimal", value: fmt(f[key], digits), title,
        onchange: (e) => {
          let v = Number(e.target.value.replace(",", "."));
          if (!Number.isFinite(v)) v = f[key];
          block.classList.remove("red"); why.textContent = "";
          if (v < min) { why.textContent = `${fmt(v, digits)} set to ${fmt(min, digits)}: ${key === "value" ? k.lim_note : "a time cannot be negative"}`; v = min; block.classList.add("red"); }
          f[key] = v; e.target.value = fmt(v, digits); renderFaultNote();
        } });
      const isOn = f.kind === "friction" ? active[f.joint] !== undefined : app.status && app.status.extra_mass_kg > 0;
      block.append(
        el("div", { class: "ftop" },
          el("span", { class: "dot" + (isOn ? " on" : ""), title: isOn ? "Acting now" : "Not acting now" }),
          el("span", { class: "fname", title: k.note }, f.kind === "friction" ? "Friction" : "Mass on the trunk"),
          f.kind === "friction"
            ? el("select", { "aria-label": "Joint", onchange: (e) => { f.joint = e.target.value; renderFaultNote(); } },
              app.init.joints.map((j) => el("option", { value: j, text: j, selected: j === f.joint })))
            : el("span", { class: "grow" }),
          el("button", { class: "rst", title: "Remove the row", onclick: () => { app.faultsDraft.splice(i, 1); renderFaults(); } }, "\u2715")),
        el("div", { class: "fbot" },
          el("label", { title: k.note }, f.kind === "friction" ? "Factor" : "Mass", num("value", k.min, k.lim_note, 2), el("span", { class: "unit" }, k.unit)),
          el("label", {}, "Start", num("start", 0, "Seconds after the last reset", 1), el("span", { class: "unit" }, "s")),
          el("label", { title: "0 lasts to the end of the run" }, "Length", num("duration", 0, "0 lasts to the end of the run", 1), el("span", { class: "unit" }, "s"))),
        why);
      box.append(block);
    });
    renderFaultNote();
  }
  function renderFaultNote() {
    const applied = JSON.stringify(app.appliedFaults || app.init.faults) === JSON.stringify(app.faultsDraft);
    $("#faultNote").textContent = applied ? "Source of every row: scenario. Rows stay across resets and count from t = 0; length 0 lasts to the end."
      : "Changed rows are not in the simulation until you press Apply.";
    $("#faultNote").className = applied ? "note" : "note warnText";
  }

  // ---- runs, events, status -----------------------------------------------------------------
  function renderRuns() {
    const box = $("#runList"); if (!box) return; box.textContent = "";
    if (!app.runs.length) { box.append(el("p", { class: "note" }, "A run is recorded when it ends (reset, sequence, or a new setting). Tick one to draw it faintly on the plots.")); return; }
    app.runs.forEach((r) => {
      const s = r.summary;
      box.append(el("div", { class: "runrow" },
        el("input", { type: "checkbox", checked: !!r.overlay, title: "Draw on the plots", onchange: (e) => { r.overlay = e.target.checked; app.dirty = true; } }),
        el("span", {}, `#${r.id} ${r.sequence || r.label}, ${fmt(s.duration, 1)} s${r.faults.length ? `, ${r.faults.length} fault row(s)` : ""}${r.fell ? ", fell" : ""}`),
        el("button", { onclick: () => exportCsv(r) }, "CSV")));
    });
  }
  function addEvents(list) {
    app.events.push(...list);
    while (app.events.length > 200) app.events.shift();
    const ol = $("#events"); if (!ol) return;
    ol.textContent = "";
    app.events.slice(-60).reverse().forEach((e) => ol.append(el("li", { class: e.level }, el("b", {}, `${fmt(e.t, 2)} s`), " ", e.text)));
  }
  function renderStatus() {
    const st = app.status, s = app.stats, init = app.init;
    if (!st) return;
    const [vx, vy, wz] = st.command;
    const behind = app.rt < 0.95 && !app.paused && !st.fallen;
    $("#run").textContent = app.paused ? "Run" : "Pause";
    $("#run").classList.toggle("on", app.paused);
    $("#speed").value = String(app.speed);
    const parts = [
      el("span", {}, el("b", {}, "t "), `${fmt(st.t, 2)} s`),
      el("span", { class: behind ? "warn" : "" }, `sim/real \u00d7${fmt(app.rt * app.speed, 2)}${behind ? " (machine too slow)" : ""}`),
      el("span", {}, modeLabel(st.mode)),
      init.settings.mode === "policy" ? el("span", {}, `cmd vx ${fmt(vx, 2)} m/s, vy ${fmt(vy, 2)} m/s, wz ${fmt(wz, 2)} rad/s (${st.command_source})`) : null,
      st.sequence ? el("i", {}, `${st.sequence.label}: ${fmt(st.sequence.left_s, 1)} s left`) : null,
      app.paused ? el("span", { class: "warn" }, "paused") : null,
      st.fallen ? el("span", { class: "bad" }, "fell") : null,
      !st.fallen && st.down ? el("span", { class: "bad", title: "More than 5 % of the floor force over the last 1 s goes through parts other than the feet (GATE 1 limit)" }, "off its feet") : null,
      el("span", { title: `Means over the last ${init.window_s} s of simulated time; shown once ${init.window_s} s have run since the reset` },
        `${init.window_s} s means: legs ${s && s.ready ? fmt(s.leg_copper_w, 2) : "\u2013"} W copper, speed ${s && s.ready ? fmt(s.speed, 3) : "\u2013"} m/s, ` +
        `turn ${s && s.ready ? fmt(s.yaw_rate, 2) : "\u2013"} rad/s, max tilt ${s && s.ready ? fmt(s.max_tilt_deg, 1) : "\u2013"} deg, ` +
        `knee L/R ${s && s.ready && s.knee_ratio !== null ? fmt(s.knee_ratio, 2) : "\u2013"}`),
      hottestSpan(s, init),
      el("small", {}, `MuJoCo ${init.meta.mujoco}, BAM ${init.meta.bam} ${init.meta.bam_model}, microduck_rl ${init.meta.microduck_rl_commit.slice(0, 7)}`),
    ];
    const bar = $("#status"); bar.textContent = ""; parts.forEach((p) => p && bar.append(p));
    const seq = $("#seqState");
    if (st.sequence) seq.textContent = `${st.sequence.label}: ${fmt(st.sequence.left_s, 1)} s left. A command from you ends it.`;
    else seq.textContent = "Each sequence starts with a reset. Commands are GATE 1's: walk 0.3 m/s, turn 1.0 rad/s.";
    const applied = app.appliedFaults || app.init.faults;
    document.querySelectorAll("#faultRows .fault").forEach((block, i) => {
      const f = app.faultsDraft[i], dot = block.querySelector(".dot");
      if (!f || !dot) return;
      const sent = applied.some((a) => JSON.stringify(a) === JSON.stringify(f));
      const on = sent && (f.kind === "friction" ? st.friction_scale[f.joint] !== undefined : st.extra_mass_kg > 0);
      dot.className = "dot" + (on ? " on" : "");
      dot.title = on ? "Acting now" : sent ? "Not acting now (outside its time window)" : "Not applied yet";
    });
  }
  function hottestSpan(s, init) {
    const row = app.lastRow, limit = init.settings.limit_c;
    let joint = null, temp = -Infinity;
    if (row) init.joints.forEach((j) => { const v = row["T_" + j]; if (Number.isFinite(v) && v > temp) { temp = v; joint = j; } });
    if (!joint) return el("span", {}, "hottest servo \u2013");
    let left = "\u2013";
    if (s && s.ready) {
      const v = s.time_to_limit_s[joint];
      left = v === null ? "never" : v <= 0 ? "past it" : v < 600 ? `${fmt(v, 0)} s` : `${fmt(v / 60, 1)} min`;
    }
    const over = temp > limit, warn = s && s.ready && s.time_to_limit_s[joint] !== null;
    return el("span", { class: over ? "bad" : warn ? "warn" : "",
      title: `Model temperature now (one thermal node per servo, assumed C and R_th). Time to the ${limit} \u00b0C ` +
        `Temperature Limit at the heat of the last ${init.window_s} s; never when the steady state stays under it.` },
      `hottest servo ${joint.replace("_", " ")} ${fmt(temp, 1)} \u00b0C, to ${limit} \u00b0C: ${left}`);
  }
  function renderAll() {
    renderCommands(); renderSettings(); renderFaults(); renderRuns(); renderStatus(); syncCommand();
    app.dirty = true;
  }

  // ---- plots --------------------------------------------------------------------------------
  function jointSeries(j) {
    return PAIRS.includes(j) ? [["left_" + j, "left"], ["right_" + j, "right"]] : [[j, j]];
  }
  function drawPlots() {
    const c = app.run.cols, t = c.t;
    const t1 = Math.max(t.length ? t[t.length - 1] : 0, app.window), t0 = t1 - app.window;
    const js = jointSeries(app.joint), label = app.joint.replace("_", " ");
    const ambient = app.init.settings.ambient_c;
    const S = (cols, key, o) => ({ t: cols.t, y: cols[key] || [], ...o });
    const axes = [
      { title: "Forward speed, 1 s mean (m/s)", min: [-0.05, 0.35], series: [S(c, "v_fwd", { name: "speed", color: COL[0] }), S(c, "cmd_vx", { name: "command vx", color: COL[1], dash: true })] },
      { title: "Turn rate, 1 s mean (rad/s)", min: [-0.3, 0.3], series: [S(c, "yaw_rate", { name: "turn rate", color: COL[0] }), S(c, "cmd_wz", { name: "command wz", color: COL[1], dash: true })] },
      { title: `Copper heat, ${label}, 1 s mean (W)`, min: [0, 0.2], series: js.map(([k, n], i) => S(c, "cu1_" + k, { name: n, color: COL[i] })) },
      { title: `Motor torque, ${label}, 20 ms mean (N m)`, min: [-0.05, 0.05], series: js.map(([k, n], i) => S(c, "tau_" + k, { name: n, color: COL[i] })) },
      { title: `Model temperature, ${label} (\u00b0C)`, min: [ambient, ambient + 0.5], series: js.map(([k, n], i) => S(c, "T_" + k, { name: n, color: COL[i] })) },
    ];
    app.runs.filter((r) => r.overlay).forEach((r, n) => {
      const o = { alpha: 0.4, width: 1, color: COL[3 + n] };
      axes[0].series.push(S(r.cols, "v_fwd", { ...o, name: `run #${r.id}` }));
      axes[1].series.push(S(r.cols, "yaw_rate", { ...o, name: `run #${r.id}` }));
      js.forEach(([k], i) => {
        axes[2].series.push(S(r.cols, "cu1_" + k, { ...o, name: i ? "" : `run #${r.id}` }));
        axes[3].series.push(S(r.cols, "tau_" + k, { ...o, name: i ? "" : `run #${r.id}` }));
        axes[4].series.push(S(r.cols, "T_" + k, { ...o, name: i ? "" : `run #${r.id}` }));
      });
    });
    SimPlot.stacked(plotCanvas, axes, t0, t1);
  }

  let lastStatus = 0;
  function frame(now) {
    pollGamepad(now);
    if (app.dirty && $("#interactive").style.display !== "none") {
      app.dirty = false;
      drawPlots(); view.draw();
      if (now - lastStatus > 200) { lastStatus = now; renderStatus(); syncCommand(); }
    }
    requestAnimationFrame(frame);
  }

  // ---- operator input -----------------------------------------------------------------------
  function onKey(e) {
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || $("#report").style.display !== "none") return;
    const [vx, vy, wz] = app.status ? app.status.command : [0, 0, 0];
    const k = e.key;
    let cmd = null;
    if (k === "ArrowUp") cmd = [0.3, vy, wz];
    else if (k === "ArrowDown") cmd = [-0.3, vy, wz];
    else if (k === "ArrowLeft") cmd = [vx, 0.2, wz];
    else if (k === "ArrowRight") cmd = [vx, -0.2, wz];
    else if (k === "a" || k === "A") cmd = [vx, vy, 1.5];
    else if (k === "e" || k === "E") cmd = [vx, vy, -1.5];
    else if (k === " ") { e.preventDefault(); send({ type: "stop" }); return; }
    if (!cmd) return;
    e.preventDefault();
    if (app.init.settings.mode !== "policy") return;
    send({ type: "input", vx: cmd[0], vy: cmd[1], wz: cmd[2] });
  }
  function pollGamepad(now) {
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    const pad = Array.from(pads || []).find((p) => p && p.connected);
    const label = $("#gamepad");
    if (!pad) { if (app.gamepad.id) { app.gamepad.id = null; label.textContent = "Gamepad: none connected"; } return; }
    const dz = (v) => (Math.abs(v) < 0.12 ? 0 : v);
    const cmd = [-dz(pad.axes[1] || 0) * 0.3, -dz(pad.axes[0] || 0) * 0.2, -dz(pad.axes[2] || 0) * 1.5];
    app.gamepad.id = pad.id;
    label.textContent = `Gamepad: ${pad.id.slice(0, 40)}; left stick vx ${fmt(cmd[0], 2)} vy ${fmt(cmd[1], 2)}, right stick wz ${fmt(cmd[2], 2)}; B stops`;
    if (pad.buttons[1] && pad.buttons[1].pressed) { if (now - app.gamepad.sent > 300) { app.gamepad.sent = now; send({ type: "stop" }); } return; }
    const moved = cmd.some((v, i) => Math.abs(v - app.gamepad.last[i]) > 0.01);
    if (moved && now - app.gamepad.sent > 50 && app.init.settings.mode === "policy") {
      app.gamepad.last = cmd; app.gamepad.sent = now;
      send({ type: "input", vx: cmd[0], vy: cmd[1], wz: cmd[2] });
    }
  }

  // ---- export / import ----------------------------------------------------------------------
  function download(name, text, type) {
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  const stamp = (d) => d.toISOString().slice(0, 19).replace(/[:T]/g, "-");
  function exportCsv(run) {
    const keys = Object.keys(run.cols);
    const lines = [keys.join(",")];
    for (let i = 0; i < run.n; i++) lines.push(keys.map((k) => (Number.isFinite(run.cols[k][i]) ? run.cols[k][i] : "")).join(","));
    download(`microduck_live_run${run.id}_${run.settings.mode}_${stamp(run.started)}.csv`, lines.join("\n"), "text/csv");
  }
  function exportSetup() {
    const setup = { app: app.init.app, settings: app.settingsDraft, faults: app.faultsDraft,
      command: app.status ? app.status.command : [0, 0, 0], joint: app.joint, window_s: app.window };
    download(`microduck_live_setup_${stamp(new Date())}.json`, JSON.stringify(setup, null, 2), "application/json");
  }
  function importSetup(e) {
    const file = e.target.files[0]; if (!file) return;
    file.text().then((text) => {
      const s = JSON.parse(text);
      if (s.faults) send({ type: "faults", rows: s.faults });
      send({ type: "reset", settings: s.settings || {} });
      if (s.joint) setJoint(s.joint);
      if (s.command && (s.settings || {}).mode !== "gantry_hold" && (s.settings || {}).mode !== "gantry_squat")
        setTimeout(() => send({ type: "input", vx: s.command[0], vy: s.command[1], wz: s.command[2] }), 300);
    }).catch((err) => addEvents([{ t: 0, level: "warn", text: `setup not loaded: ${err.message}` }]));
    e.target.value = "";
  }

  // ---- tabs and report ----------------------------------------------------------------------
  function showTab(name) {
    $("#interactive").style.display = name === "interactive" ? "" : "none";
    $("#report").style.display = name === "report" ? "" : "none";
    $("#tab-interactive").classList.toggle("on", name === "interactive");
    $("#tab-report").classList.toggle("on", name === "report");
    if (name === "report") Report.render($("#report"), app);
    else app.dirty = true;
  }

  window.addEventListener("load", () => { showTab("interactive"); connect(); });
  window.MicroduckApp = app;
})();
