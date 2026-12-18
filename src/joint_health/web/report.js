/* report.js: the Report tab. Every number comes from /api/report (the committed GATE results
 * and the live session's parameter table) or from runs recorded in this page. */
(function (root) {
  "use strict";
  const fmt = root.SimPlot.fmt;

  function el(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) (k === "class" ? (e.className = v) : e.setAttribute(k, v));
    for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(String(k)));
    return e;
  }
  const table = (head, rows, cls = "") => el("table", { class: "rep " + cls },
    el("thead", {}, el("tr", {}, head.map((h) => el("th", {}, h)))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, c))))));
  const pct = (x) => `${x >= 0 ? "+" : ""}${fmt(100 * x, 1)} %`;
  const mm = (a, d) => (a ? `${fmt(a.mean, d)} (${fmt(a.min, d)} to ${fmt(a.max, d)})` : "\u2013");
  const verdict = (ok) => el("span", { class: ok ? "ok" : "bad" }, ok ? "pass" : "fail");

  async function render(box, app) {
    box.textContent = "";
    box.append(el("p", { class: "note" }, "Loading the report from the local server\u2026"));
    let r;
    try {
      r = await (await fetch("/api/report", { cache: "no-store" })).json();
    } catch (err) {
      box.textContent = ""; box.append(el("p", { class: "bad" }, `Report not loaded: ${err.message}`)); return;
    }
    box.textContent = "";
    const doc = el("article", { class: "report" });
    box.append(doc);
    const h2 = (n, t) => doc.append(el("h2", {}, `${n}. ${t}`));
    const p = (...k) => doc.append(el("p", {}, ...k));

    doc.append(el("h1", {}, "Microduck joint health: simulation report"),
      el("p", { class: "note" }, `Simulation only. MuJoCo ${r.meta.mujoco}, BAM ${r.meta.bam} model ${r.meta.bam_model}, ` +
        `microduck_rl ${r.meta.microduck_rl_commit.slice(0, 7)}, scene ${r.meta.scene}. Copper heat is ` +
        "(torque / kt)\u00b2 R from the BAM fit. Temperature is one thermal node per servo (PLAN.md section 4), heated by " +
        "copper and friction heat, with an assumed heat capacity and thermal resistance."));

    h2(1, "Status of this build");
    doc.append(el("ul", {},
      el("li", {}, "Built before PLAN.md milestone M3, at the owner's request: the page and the console show the M1 data and " +
        "the M2 thermal model. The health score and the detector alarms (M3) come later."),
      el("li", {}, "No 3D study tab: this project monitors servos of a robot whose mechanical design it does not change; there is no casing or frame load case to study."),
      el("li", {}, "No Electronics tab: the servo electronics are inside the XL330 modules and are not modelled; the BAM fit stands in for them."),
      el("li", {}, "No state estimator: the simulation reads true joint states; the detectors that would need one come with M3."),
      el("li", {}, "No loop analysis: the controller is a neural network policy (velstand.onnx), not a linear loop with margins to compute."),
      el("li", {}, "Sensitivity: GATE 2 solves every thermal result with the heat capacity and the thermal resistance at " +
        "0.7, 1.0 and 1.3 times their values (section 4). No other input has been perturbed in this build.")));

    h2(2, "GATE 0: healthy squat against PLAN.md section 3");
    const g0 = r.gate0;
    if (!g0) p("results/gate0/summary.json not found.");
    else {
      p(`${g0.criterion}. Window ${g0.window_s[0]} to ${g0.window_s[1]} s, tolerance ${fmt(100 * g0.tolerance, 0)} %. Result: `, verdict(g0.pass), ".");
      doc.append(table(["Case", "Left knee ref. (W)", "Left knee sim (W)", "Diff.", "Right knee ref. (W)", "Right knee sim (W)", "Diff.", "L/R ref.", "L/R sim", "In tolerance"],
        g0.cases.map((c) => [c.case, fmt(c.reference_left_w, 3), fmt(c.left_copper_w, 3), pct(c.left_difference), fmt(c.reference_right_w, 3),
          fmt(c.right_copper_w, 3), pct(c.right_difference), fmt(c.reference_ratio, 2), fmt(c.ratio, 2), c.within_tolerance === undefined ? "\u2013" : (c.within_tolerance ? "yes" : "no")])));
      const th = g0.time_step_halving;
      if (th) p(`Time-step halving (5 ms to 2.5 ms), healthy squat: left knee ${fmt(th.left_knee.step_5ms_w, 4)} W to ${fmt(th.left_knee.step_2p5ms_w, 4)} W (${pct(th.left_knee.difference)}), ` +
        `right knee ${fmt(th.right_knee.step_5ms_w, 4)} W to ${fmt(th.right_knee.step_2p5ms_w, 4)} W (${pct(th.right_knee.difference)}).`);
    }

    h2(3, "GATE 1: walking with the velstand v11 policy");
    const g1 = r.gate1;
    if (!g1) p("results/gate1/summary.json not found.");
    else {
      const v = g1.verdict;
      doc.append(el("ul", {},
        el("li", {}, `Travels forward: ${g1.criteria.travels_forward}. Result: `, verdict(v.travels_forward), "."),
        el("li", {}, `Loads the legs more: ${g1.criteria.loads_legs_more}. Lowest walking ${fmt(v.lowest_walking_leg_copper_w, 2)} W, ` +
          `highest standing ${fmt(v.highest_standing_leg_copper_w, 2)} W, ratio ${fmt(v.load_ratio, 2)}. Result: `, verdict(v.loads_legs_more), ".")));
      p(`Seeds ${g1.seeds.join(", ")}; ${g1.duration_s} s runs; means over ${g1.window_s[0]} to ${g1.window_s[1]} s; mean (min to max) over the seeds.`);
      const A = g1.aggregates, sc = Object.keys(A);
      const cmd = (k) => (g1.commands[k] ? `(${g1.commands[k].join(", ")})` : "open-loop squat");
      doc.append(table(["Scenario", "Command (vx, vy, wz)", "Leg copper (W)", "Left knee (W)", "Right knee (W)", "Knee L/R", "Speed (m/s)", "Turn rate (rad/s)", "Max tilt (deg)"],
        sc.map((k) => [k.replace("_", " "), cmd(k), mm(A[k].leg_copper_w, 2), mm(A[k].left_knee_copper_w, 3), mm(A[k].right_knee_copper_w, 3),
          mm(A[k].knee_ratio, 2), mm(A[k].forward_speed_mps, 3), mm(A[k].yaw_rate_radps, 2), mm(A[k].tilt_max_deg, 1)])));
    }

    h2(4, "GATE 2: servo temperature, 60 minutes of repeated GATE 1 heat");
    const g2 = r.gate2;
    if (!g2) p("results/gate2/summary.json not found.");
    else {
      const v = g2.verdict, ck = g2.checks, P = g2.parameters, f = g2.factors;
      p(`C = ${P.capacity_j_per_k} J/K and R_th = ${P.resistance_k_per_w} K/W (time constant ${fmt(g2.time_constant_s, 0)} s), ` +
        `air ${P.ambient_c} \u00b0C, limit ${P.limit_c} \u00b0C. Heat: ${g2.heat_definition}, seeds ${g2.seeds.join(", ")}, ` +
        `${g2.window_s[0]} to ${g2.window_s[1]} s of each, repeated for ${fmt(g2.duration_s / 60, 0)} min from the air temperature. ` +
        `Brackets: lowest and highest over C and R_th at ${f.join(", ")} times their values (9 combinations).`);
      const range = (x) => `${fmt(x.nominal, 1)} (${fmt(x.min, 1)} to ${fmt(x.max, 1)})`;
      doc.append(table(["Scenario", "Hottest servo", "Copper + friction (W)", "After 10 min (\u00b0C)", "After 30 min (\u00b0C)", "After 60 min (\u00b0C)", "Steady state (\u00b0C)", "Time to limit"],
        Object.entries(g2.scenarios).map(([k, s]) => [k.replace("_", " "), s.hottest_joint.replace("_", " "), `${fmt(s.copper_w, 3)} + ${fmt(s.friction_w, 3)}`,
          range(s.temp_c["10_min"]), range(s.temp_c["30_min"]), range(s.temp_c["60_min"]), range(s.steady_c),
          s.time_to_limit_s === null ? "never" : `${fmt(s.time_to_limit_s, 0)} s`])));
      const h = g2.hottest_anywhere;
      p(`Highest temperature in any scenario and combination: ${fmt(h.temp_c, 1)} \u00b0C (${h.joint.replace("_", " ")}, ${h.scenario.replace("_", " ")}). ` +
        `Reference table of PLAN.md section 4: `, verdict(v.reference_table_ok), `. Energy balance: largest closure error ${ck.energy_closure_max_relative.toExponential(1)} of the heat in: `,
        verdict(v.energy_balance_ok), `. Time resolution halved: ${ck.step_change_max_k.toExponential(1)} K: `, verdict(v.step_check_ok), ".");
      p("The full report and plot are results/gate2/report.md and results/gate2/gate2.png in the repository.");
    }

    h2(5, "Live session in this page");
    const runs = app.runs.slice();
    if (app.run && app.run.n > 50) runs.unshift({ ...app.run, summary: null, current: true });
    if (!runs.length) p("No run recorded yet. A run is recorded when it ends (reset, a sequence, new settings).");
    else doc.append(table(["Run", "Driven by", "Sequence", "Faults", "Length (s)", "Mean leg copper (W)", "Mean speed (m/s)", "Mean turn rate (rad/s)", "Max tilt (deg)", "Fell"],
      runs.map((run) => {
        const s = run.summary || summariseLive(run, app);
        return [run.current ? `#${run.id} (running)` : `#${run.id}`, run.label, run.sequence || "\u2013",
          run.faults.length ? run.faults.map(faultText).join("; ") : "none", fmt(s.duration, 1), fmt(s.legCopper, 2), fmt(s.speed, 3), fmt(s.yaw, 2), fmt(s.maxTilt, 1), run.fell ? "yes" : "no"];
      })));
    p("Live heat values are means of the per-step copper loss over each 20 ms row; the plots and the status bar use 1 s and 5 s means of those rows. " +
      "Live temperatures are the model temperature at the end of each row.");

    h2(6, "Configuration and sources");
    const all = r.params.concat(r.commands.map((c) => ({ ...c, group: "Operator command limits", value: `${c.min} to ${c.max}` })));
    doc.append(table(["Group", "Parameter", "Value", "Unit", "Source"], all.map((q) => [q.group, q.label,
      typeof q.value === "number" ? (Math.abs(q.value) > 0 && Math.abs(q.value) < 1e-3 ? q.value.toExponential(3) : String(+q.value.toPrecision(6))) : String(q.value),
      q.unit || "", q.source]), "small"));

    h2(7, "Data provenance");
    const prov = Object.entries(r.provenance).sort((a, b) => b[1] - a[1]);
    p(`${prov.reduce((s, [, n]) => s + n, 0)} input rows: ` + prov.map(([k, n]) => `${k} ${n}`).join(", ") + ".");
    const needs = all.filter((q) => /^(estimate|project placeholder|no data)/i.test(q.source));
    p(needs.length ? `Rows still needing data: ${needs.map((q) => q.label).join(", ")}.` : "No row is an estimate, a placeholder or missing data. The BAM values are an effective fit published by Rhoban, not data-sheet values.");

    h2(8, "Method");
    doc.append(el("ul", {},
      el("li", {}, `Plant: the upstream MJCF (${r.meta.scene}), MuJoCo ${r.meta.mujoco}, 5 ms step.`),
      el("li", {}, `Servos: BAM ${r.meta.bam_model} through upstream infer_policy.py (kp_fw ${r.meta.kp_fw}, voltage floor ${r.meta.vin_min} V), ` +
        `servo mix ${r.meta.servo_overrides.map((o) => `${o[0]} -> ${o[1]}`).join("; ")}, other joints xl330.`),
      el("li", {}, "Policy: velstand.onnx of microduck-policies v11 at 50 Hz, observation built by upstream PolicyInference; command delay of 3 to 6 physics steps when on, as in training."),
      el("li", {}, "Gantry modes: a virtual gantry holds the trunk (PLAN.md section 8, the M0 probe); the squat is open loop at 1 Hz."),
      el("li", {}, "Heat: copper loss per step, (motor torque / kt)\u00b2 R, with kt and R from the BAM fit; friction heat is the work of the friction-loss constraint and joint damping."),
      el("li", {}, "Faults act on the model itself: a friction factor sets every BAM friction term of a joint to factor times its fit (never compounding); a mass is added to the trunk body."),
      el("li", {}, "Temperature: C dT/dt = P_heat \u2212 (T \u2212 T_air) / R_th for each servo, solved exactly for the heat of each 5 ms step " +
        "(heat held over the step). Every servo starts at the air temperature at a reset. Steady state T_air + P R_th and the time to the limit " +
        "use the heat of the last 5 s. Past the Temperature Limit the real servo turns its torque off (Shutdown(63) default); the simulation " +
        "keeps it on and raises an alarm.")));

    h2(9, "Verification");
    const gd = r.golden;
    p(`Golden runs: the live session and the batch runner share one stepping loop. These runs were recorded from the code at ${gd.recorded_at} ` +
      `on ${gd.recorded_on.join(", MuJoCo ")} and must stay bit for bit the same (${gd.test}).`);
    doc.append(table(["Run", "Description", "sha256 of the recorded arrays"], gd.cases.map((c) => [c.name, c.description, el("code", {}, c.sha256.slice(0, 16) + "\u2026")])));
    p("After the loop moved into the shared session, scripts/gate0_reproduce.py and scripts/gate1_walking.py were run again and left results/ unchanged.");
    p("Thermal model: tests/test_thermal.py checks the reference table of PLAN.md section 4, an independent ODE solver (error under 1e-6 K), " +
      "the energy balance and the repeated profile; tests/test_live_session.py checks that the live temperatures equal the same model run on " +
      "the per-step heat of a twin simulation.");

    doc.append(el("p", { class: "note" }, "Duck meshes are not used on this page: the upstream meshes are CC BY-NC-SA 4.0 (Pollen Robotics); the 3D view draws boxes around the collision shapes instead."));
  }

  function faultText(f) {
    const span = f.duration > 0 ? `${f.start} to ${f.start + f.duration} s` : `from ${f.start} s`;
    return f.kind === "friction" ? `${f.joint} friction x${f.value} ${span}` : `+${f.value} kg on trunk ${span}`;
  }
  function summariseLive(run, app) {
    const c = run.cols, legs = app.init.legs, t = c.t;
    const mean = (a) => { let s = 0, n = 0; for (const v of a) if (Number.isFinite(v)) { s += v; n++; } return n ? s / n : NaN; };
    return { duration: t[t.length - 1] - t[0], legCopper: mean(t.map((_, i) => legs.reduce((s, j) => s + (c["cu_" + j][i] || 0), 0))),
      speed: mean(c.v_fwd || []), yaw: mean(c.yaw_rate || []), maxTilt: Math.max(...(c.tilt || [0]).filter(Number.isFinite)) };
  }

  root.Report = { render };
})(typeof self !== "undefined" ? self : this);
