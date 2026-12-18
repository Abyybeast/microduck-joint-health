/* schematic.js: the duck as boxes and sticks on a canvas, orthographic, orbit with the mouse.
 * Boxes are the bounding boxes of the model's collision shapes (sent by the server), never the
 * upstream meshes, which are CC BY-NC-SA (PLAN.md section 10). Right-handed projection: the camera
 * sits at azimuth az (about +z) and elevation el; screen x = p.r, screen y = p.u, depth = p.f. */
(function (root) {
  "use strict";
  const DEG = Math.PI / 180;
  const VIEWS = { "3D": [-50, 20], Front: [0, 0], Side: [-90, 0], Top: [-90, 89] };

  function quatMat(q) {
    const [w, x, y, z] = q;
    return [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
      2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
      2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)];
  }
  const mul = (A, v) => [A[0] * v[0] + A[1] * v[1] + A[2] * v[2], A[3] * v[0] + A[4] * v[1] + A[5] * v[2], A[6] * v[0] + A[7] * v[1] + A[8] * v[2]];
  const matmul = (A, B) => { const C = new Array(9); for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) C[3 * i + j] = A[3 * i] * B[j] + A[3 * i + 1] * B[3 + j] + A[3 * i + 2] * B[6 + j]; return C; };
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

  /** MATLAB parula, 9 stops, for the heat colour scale. */
  const PARULA = [[53, 42, 135], [15, 92, 221], [18, 125, 216], [7, 156, 207], [21, 177, 180], [89, 189, 140], [165, 190, 107], [225, 185, 82], [249, 251, 14]];
  function parula(x) {
    const v = Math.min(1, Math.max(0, x)) * (PARULA.length - 1), i = Math.min(PARULA.length - 2, Math.floor(v)), f = v - i;
    const c = PARULA[i].map((a, k) => Math.round(a + (PARULA[i + 1][k] - a) * f));
    return `rgb(${c[0]},${c[1]},${c[2]})`;
  }

  function Schematic(canvas, opts = {}) {
    let init = null, pose = null, heat = {}, selected = null, fallen = false, trail = [];
    // zoom is relative to the fit, so the duck stays framed when the window changes size
    let az = VIEWS["3D"][0] * DEG, el = VIEWS["3D"][1] * DEG, zoom = 1, pxPerM = 1, heatMax = 1.0;
    const onPick = opts.onPick || (() => {});
    let drag = null, lastJoints = [];

    function camera() {
      const r = [-Math.sin(az), Math.cos(az), 0];
      const u = [-Math.sin(el) * Math.cos(az), -Math.sin(el) * Math.sin(az), Math.cos(el)];
      return { r, u, f: cross(r, u) };
    }

    function setInit(message) { init = message; pose = message.pose; trail = []; draw(); }
    function setPose(p, h, isFallen) {
      pose = p; heat = h || heat; fallen = !!isFallen;
      if (init) {
        const b = init.trunkBody, x = pose.body_pos[b];
        const last = trail[trail.length - 1];
        if (!last || Math.hypot(x[0] - last[0], x[1] - last[1]) > 0.003) trail.push([x[0], x[1]]);
        if (trail.length > 2000) trail.shift();
      }
    }
    function setSelected(name) { selected = name; }
    function setView(name) { [az, el] = VIEWS[name].map((d) => d * DEG); zoom = 1; draw(); }
    function setHeatMax(w) { heatMax = w; }

    function draw() {
      const { ctx, w, h } = root.SimPlot.fit(canvas);
      if (!init || !pose) return;
      const cam = camera();
      const trunk = pose.body_pos[init.trunkBody];
      const centre = [trunk[0], trunk[1], 0.12];
      pxPerM = Math.min(w / 0.32, h / 0.42) * zoom;
      const S = (p) => { const q = sub(p, centre); return [w / 2 + dot(q, cam.r) * pxPerM, h * 0.55 - dot(q, cam.u) * pxPerM, dot(q, cam.f)]; };
      const light = (() => { const l = cam.f.map((v, i) => 0.6 * v + 0.8 * cam.u[i]); const n = Math.hypot(...l); return l.map((v) => v / n); })();

      // floor grid every 50 mm around the duck, and the trunk's path
      ctx.lineWidth = 1; ctx.strokeStyle = "#e3e3e3";
      const g0x = Math.round(centre[0] / 0.05) * 0.05, g0y = Math.round(centre[1] / 0.05) * 0.05;
      ctx.beginPath();
      for (let k = -6; k <= 6; k++) {
        let a = S([g0x + k * 0.05, g0y - 0.3, 0]), b = S([g0x + k * 0.05, g0y + 0.3, 0]);
        ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
        a = S([g0x - 0.3, g0y + k * 0.05, 0]); b = S([g0x + 0.3, g0y + k * 0.05, 0]);
        ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
      }
      ctx.stroke();
      if (trail.length > 1) {
        ctx.strokeStyle = "#0072BD"; ctx.globalAlpha = 0.5; ctx.beginPath();
        trail.forEach((p, i) => { const s = S([p[0], p[1], 0]); if (i) ctx.lineTo(s[0], s[1]); else ctx.moveTo(s[0], s[1]); });
        ctx.stroke(); ctx.globalAlpha = 1;
      }

      // boxes, back faces culled, far to near
      const faces = [];
      const QUADS = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]];
      for (const box of init.schematic.boxes) {
        const bR = quatMat(pose.body_quat[box.body]), bp = pose.body_pos[box.body];
        const R = matmul(bR, box.rot), c = mul(bR, box.pos).map((v, i) => v + bp[i]);
        const corners = [];
        for (const sx of [-1, 1]) for (const sy of [-1, 1]) for (const sz of [-1, 1]) {
          const l = mul(R, [sx * box.half[0], sy * box.half[1], sz * box.half[2]]);
          corners.push([c[0] + l[0], c[1] + l[1], c[2] + l[2]]);
        }
        for (const q of QUADS) {
          const p = q.map((i) => corners[i]);
          let n = cross(sub(p[1], p[0]), sub(p[2], p[0]));
          const nn = Math.hypot(...n) || 1; n = n.map((v) => v / nn);
          if (dot(n, cam.f) <= 0) continue;
          const s = p.map(S);
          faces.push({ s, depth: (s[0][2] + s[1][2] + s[2][2] + s[3][2]) / 4, shade: 0.55 + 0.45 * Math.abs(dot(n, light)), foot: box.foot });
        }
      }
      faces.sort((a, b) => a.depth - b.depth);
      ctx.lineWidth = 0.7; ctx.strokeStyle = "#5a5f66";
      for (const f of faces) {
        const base = f.foot ? [214, 200, 176] : [196, 201, 208];
        ctx.fillStyle = `rgb(${base.map((v) => Math.round(v * f.shade)).join(",")})`;
        ctx.beginPath(); f.s.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]))); ctx.closePath();
        ctx.fill(); ctx.stroke();
      }

      // foot force arrows: vertical, 80 mm per robot weight
      const weight = init.weightN || 1;
      ctx.strokeStyle = "#77AC30"; ctx.fillStyle = "#77AC30"; ctx.lineWidth = 2;
      (pose.foot_pos || []).forEach((p, i) => {
        const fz = (opts.footForce ? opts.footForce()[i] : 0) || 0;
        if (!(fz > 0.05)) return;
        const a = S(p), b = S([p[0], p[1], p[2] + 0.08 * fz / weight]);
        ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
        ctx.beginPath(); ctx.arc(b[0], b[1], 3, 0, 2 * Math.PI); ctx.fill();
      });

      // sticks and joints on top, joints coloured by copper heat
      const names = init.joints, jp = pose.joint_pos;
      ctx.strokeStyle = "#1d1d1f"; ctx.lineWidth = 2.2;
      for (const chain of init.schematic.chains) {
        ctx.beginPath();
        chain.forEach((j, k) => { const s = S(jp[names.indexOf(j)]); if (k) ctx.lineTo(s[0], s[1]); else ctx.moveTo(s[0], s[1]); });
        ctx.stroke();
      }
      lastJoints = names.map((n, i) => { const s = S(jp[i]); return { name: n, x: s[0], y: s[1], d: s[2] }; });
      for (const j of lastJoints.slice().sort((a, b) => a.d - b.d)) {
        const v = heat[j.name];
        ctx.fillStyle = Number.isFinite(v) ? parula(v / heatMax) : "#ffffff";
        ctx.strokeStyle = "#1d1d1f"; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.arc(j.x, j.y, 6, 0, 2 * Math.PI); ctx.fill(); ctx.stroke();
        if (j.name === selected) { ctx.strokeStyle = "#D95319"; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.arc(j.x, j.y, 10, 0, 2 * Math.PI); ctx.stroke(); }
      }

      drawOverlay(ctx, w, h, cam);
    }

    function drawOverlay(ctx, w, h, cam) {
      ctx.font = root.SimPlot.FONT; ctx.fillStyle = "#262626";
      // colour bar
      const bx = w - 26, by = 30, bh = Math.min(160, h - 90);
      for (let i = 0; i < bh; i++) { ctx.fillStyle = parula(1 - i / bh); ctx.fillRect(bx, by + i, 12, 1); }
      ctx.strokeStyle = "#262626"; ctx.lineWidth = 1; ctx.strokeRect(bx + 0.5, by + 0.5, 12, bh);
      ctx.fillStyle = "#262626"; ctx.textAlign = "right"; ctx.textBaseline = "middle";
      ctx.fillText(`\u2265${heatMax}`, bx - 3, by); ctx.fillText("0", bx - 3, by + bh);
      ctx.textBaseline = "bottom"; ctx.fillText("Copper heat, 1 s mean (W)", w - 8, by - 6);
      // axis triad
      const ox = 34, oy = h - 34;
      [["x", [1, 0, 0], "#A2142F"], ["y", [0, 1, 0], "#77AC30"], ["z", [0, 0, 1], "#0072BD"]].forEach(([n, a, c]) => {
        const ex = ox + dot(a, cam.r) * 22, ey = oy - dot(a, cam.u) * 22;
        ctx.strokeStyle = c; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(ex, ey); ctx.stroke();
        ctx.fillStyle = c; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(n, ox + dot(a, cam.r) * 30, oy - dot(a, cam.u) * 30);
      });
      // scale bar, 50 mm
      const L = 0.05 * pxPerM;
      ctx.strokeStyle = "#262626"; ctx.lineWidth = 1.5; ctx.beginPath();
      ctx.moveTo(w - 16 - L, h - 18); ctx.lineTo(w - 16, h - 18); ctx.moveTo(w - 16 - L, h - 22); ctx.lineTo(w - 16 - L, h - 14);
      ctx.moveTo(w - 16, h - 22); ctx.lineTo(w - 16, h - 14); ctx.stroke();
      ctx.fillStyle = "#262626"; ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.fillText("50 mm", w - 16 - L / 2, h - 23);
      // notes top left, wrapped so they stop short of the colour bar title
      ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillStyle = "#5f5f5f";
      const room = w - 8 - ctx.measureText("Copper heat, 1 s mean (W)").width - 24;
      let y = 8;
      for (const note of ["Schematic: boxes around the collision shapes, not the robot's meshes",
        "Drag to orbit, wheel to zoom, click a joint to plot it"]) {
        let line = "";
        for (const word of note.split(" ")) {
          const next = line ? `${line} ${word}` : word;
          if (line && ctx.measureText(next).width > room) { ctx.fillText(line, 8, y); y += 15; line = word; } else line = next;
        }
        ctx.fillText(line, 8, y); y += 16;
      }
      if (fallen) {
        ctx.fillStyle = "rgba(192,0,0,0.9)"; ctx.font = "bold 14px Helvetica, Arial, sans-serif"; ctx.textAlign = "center";
        ctx.fillText("Fell: trunk tilt past 60 deg. Reset to go on.", w / 2, 46);
      }
    }

    canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, az, el, moved: false }; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      az = drag.az - dx * 0.008; el = Math.max(-10 * DEG, Math.min(89 * DEG, drag.el + dy * 0.008));
      draw();
    });
    canvas.addEventListener("pointerup", (e) => {
      if (drag && !drag.moved) {
        const b = canvas.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
        let best = null, bd = 14;
        for (const j of lastJoints) { const d = Math.hypot(j.x - x, j.y - y); if (d < bd) { bd = d; best = j.name; } }
        if (best) onPick(best);
      }
      drag = null;
    });
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      zoom = Math.min(8, Math.max(0.25, zoom * Math.exp(-e.deltaY * 0.001)));
      draw();
    }, { passive: false });
    if (root.ResizeObserver) new root.ResizeObserver(() => draw()).observe(canvas);

    return { setInit, setPose, setSelected, setView, setHeatMax, draw, VIEWS: Object.keys(VIEWS) };
  }

  root.Schematic = Schematic;
})(typeof self !== "undefined" ? self : this);
