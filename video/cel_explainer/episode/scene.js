// Episode: Microduck joint health, a simulation study. Units: 16 per metre (the duck stands 4.3 units tall).
// The duck is Pollen Robotics' Microduck: its visual meshes from microduck_rl (CC BY-NC-SA 4.0), decimated by
// tools/export_duck.py and credited on screen. Its motion is this project's own simulation (velstand v11, the GATE 3
// walk command), with the trunk's slow drift taken out so it walks in place on a treadmill facing +x.
// Its right leg is the near one (+z); the right ankle servo turns see-through for the heat story.
// One colour, one meaning: red-orange dashes = heat, cyan = current, green = a right alarm, red = a false alarm or a
// failure, yellow = a fact. The duck's own orange parts are its paint.
import { THREE, Film, Dashes, paint, toon, flat, glass, mesh, box, rbox, cyl, cameraPath, clamp, lerp, prog, ease, back, ramp, pulse, rng } from '../engine/engine.js';

export async function build(W, H, T) {
  const C = T.cues, D = T.duration, F = new Film(W, H, { bg: '#ebe4f4' }), S = F.scene;
  const U = 16, BELT = .18;
  const HEAT = new THREE.Color('#ff4a1c'), YEL = new THREE.Color('#ffc81e'), SERVO = new THREE.Color('#3b4150'), RED = new THREE.Color('#ff3b2a');
  const canvasTex = (w, h, draw) => { const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t; };

  // ---- the duck: meshes and the simulated walk (episode/assets, made by tools/export_duck.py) ----
  const asset = f => new URL('./assets/' + f, import.meta.url);
  const [meta, MB, WB] = await Promise.all([fetch(asset('duck.json')).then(r => r.json()), fetch(asset('duck.bin')).then(r => r.arrayBuffer()), fetch(asset('walk.bin')).then(r => r.arrayBuffer())]);
  const NB = meta.bodies.length, NF = meta.frames, RATE = meta.rate, WK = new Float32Array(WB);

  // ---- painted materials: pale lilac room, one saturated cobalt bench ----
  const M = {
    wall: toon('#fff', { map: paint('#ece5f5', { seed: 31, rep: [6, 5], amount: .025, strokes: 140 }) }),
    bench: toon('#fff', { map: paint('#3557d6', { seed: 32, amount: .05, rep: [2, 1] }) }), benchF: toon('#fff', { map: paint('#2945b0', { seed: 33, amount: .05 }) }),
    dark: toon('#fff', { map: paint('#30343f', { seed: 34, amount: .03 }) }), slate: toon('#fff', { map: paint('#6c7690', { seed: 36, amount: .045 }) }),
    steel: toon('#d8dde6'), black: toon('#20232b'), brass: toon('#c9a24c'), bell: toon('#f0b53a'), card: toon('#fdfbf5'), wood: toon('#c98a4a'),
  };

  // ---- room ----
  mesh(new THREE.PlaneGeometry(40, 30), M.wall, [0, 4, -4.5], { ink: false });
  const shade = document.createElement('canvas'); shade.width = shade.height = 512; { const g = shade.getContext('2d'); g.filter = 'blur(14px)'; g.fillStyle = '#5d5886'; g.rotate(-.5); for (let i = 0; i < 4; i++) g.fillRect(-80 + i * 118, 60, 34, 700); g.fillRect(-200, 330, 900, 30); }
  mesh(new THREE.PlaneGeometry(10, 10), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(shade), transparent: true, opacity: .18, depthWrite: false }), [3.0, 5.6, -4.45]);
  box(24, .3, 8, M.bench, [0, -.15, -.6]); box(24, 7, .3, M.benchF, [0, -3.65, 3.25]);

  // ---- treadmill: the belt runs back at the duck's mean walking speed ----
  const BL = 3.9, BELTV = meta.speed_m_s * U;
  const beltTex = canvasTex(256, 64, (g) => { g.fillStyle = '#2b2e37'; g.fillRect(0, 0, 256, 64); g.fillStyle = '#3e4250'; for (let i = 0; i < 4; i++) g.fillRect(i * 64 + 8, 0, 22, 64); });
  beltTex.wrapS = beltTex.wrapT = THREE.RepeatWrapping; beltTex.repeat.set(6, 1);
  rbox(4.2, .14, 3.4, .06, M.slate, [0, .07, 0]); box(BL, .04, 3.1, toon('#fff', { map: beltTex }), [0, .16, 0], { inkId: 'belt' });
  for (const x of [-1.98, 1.98]) cyl(.09, .09, 3.16, M.steel, [x, .14, 0], { rot: [Math.PI / 2, 0, 0] });
  for (const z of [-1.62, 1.62]) box(4.1, .06, .08, M.dark, [0, .2, z]);

  // ---- big thermometer with the plain 60 degC alarm, on the bench behind the treadmill, left ----
  // it stands for the ankle servo's own temperature sensor, so its board says ANKLE
  const TX = -2.5, TZ = -1.7, ty = c => .95 + (c - 20) / 50 * 2.5;
  const board = canvasTex(256, 1024, (g, w, h) => { g.fillStyle = '#fbf7ee'; g.fillRect(0, 0, w, h); const row = y => (3.85 - y) / 3.4 * h;
    g.fillStyle = 'rgba(238,65,54,.85)'; g.fillRect(0, row(ty(60)) - 10, w, 20);
    for (let c = 20; c <= 65; c += 5) { const r = row(ty(c)); g.fillStyle = c === 60 ? '#c92b22' : '#2a2d36'; g.fillRect(118, r - 3, c % 10 ? 26 : 52, 6); if (c % 10 === 0) { g.font = '800 46px Poppins'; g.textAlign = 'right'; g.textBaseline = 'middle'; g.fillText(String(c), 108, r); } }
    g.textAlign = 'center'; g.fillStyle = '#2a2d36'; g.font = '800 44px Poppins'; g.fillText('ANKLE', 128, row(3.74)); g.font = '800 36px Poppins'; g.fillText('°C', 128, row(3.6)); });
  box(.8, 3.4, .06, toon('#fff', { map: board }), [TX, 2.15, TZ - .06]); rbox(1.0, .16, .6, .05, M.dark, [TX, .08, TZ]); box(.12, .3, .12, M.dark, [TX, .3, TZ - .1]);
  const liquidMat = toon('#ff5a1f'); mesh(new THREE.SphereGeometry(.17, 28, 16), liquidMat, [TX + .22, .62, TZ + .1]);
  const liquid = cyl(.05, .05, 1, liquidMat, [TX + .22, 1, TZ + .1], { seg: 20 });
  cyl(.1, .1, 3.0, glass('#e8f6ff', .22), [TX + .22, 2.12, TZ + .1]); mesh(new THREE.PlaneGeometry(.03, 2.6), glass('#ffffff', .5), [TX + .19, 2.2, TZ + .21]);
  const bell = new THREE.Group(); S.add(bell); bell.position.set(TX + .62, ty(60), TZ + .05);
  box(.3, .05, .05, M.dark, [-.17, .12, 0], { parent: bell }); cyl(.04, .17, .2, M.bell, [0, .02, 0], { parent: bell }); mesh(new THREE.SphereGeometry(.05, 16, 10), M.bell, [0, .15, 0], { parent: bell }); mesh(new THREE.SphereGeometry(.035, 12, 8), M.dark, [0, -.1, 0], { parent: bell });

  // ---- the duck ----
  const duck = new THREE.Group(); S.add(duck); duck.position.set(0, BELT, 0); duck.scale.setScalar(U);
  const bodyG = meta.bodies.map(() => { const g = new THREE.Group(); duck.add(g); return g; });
  const mats = new Map(), matFor = rgba => { const k = rgba.slice(0, 3).join(); if (!mats.has(k)) mats.set(k, toon(new THREE.Color().setRGB(rgba[0], rgba[1], rgba[2], THREE.SRGBColorSpace))); return mats.get(k); };
  const servos = [], bodyMeshes = meta.bodies.map(() => []);
  for (const gm of meta.geoms) {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MB, gm.pos[0], gm.pos[1]), 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(MB, gm.nrm[0], gm.nrm[1]), 3));
    geo.setIndex(new THREE.BufferAttribute(new Uint32Array(MB, gm.idx[0], gm.idx[1]), 1));
    geo.computeBoundingBox(); geo.computeBoundingSphere();
    const isServo = gm.material.startsWith('xl330'), mat = isServo ? toon('#3b4150') : matFor(gm.rgba);
    const m = mesh(geo, mat, [0, 0, 0], { parent: bodyG[gm.body] }); bodyMeshes[gm.body].push(m);
    if (isServo) servos.push({ m, mat, geo, body: gm.body, c: geo.boundingBox.getCenter(new THREE.Vector3()), box: geo.boundingBox });
  }
  // the pose at time t: positions blended, rotations slerped between the 100 Hz samples
  const qa = new THREE.Quaternion(), qb = new THREE.Quaternion();
  const pose = t => { const f = clamp(t * RATE, 0, NF - 1.0001), i = Math.floor(f), u = f - i;
    for (let b = 0; b < NB; b++) { const o = (i * NB + b) * 7, n = o + NB * 7, g = bodyG[b];
      g.position.set(lerp(WK[o], WK[n], u), lerp(WK[o + 1], WK[n + 1], u), lerp(WK[o + 2], WK[n + 2], u));
      qa.set(WK[o + 3], WK[o + 4], WK[o + 5], WK[o + 6]); qb.set(WK[n + 3], WK[n + 4], WK[n + 5], WK[n + 6]); g.quaternion.slerpQuaternions(qa, qb, u); } };
  // where every servo is in the world, per sample (computed once, so effects and camera can look ahead and behind)
  const NS = servos.length, SW = new Float32Array(NF * NS * 3), v3 = new THREE.Vector3();
  for (let f = 0; f < NF; f++) { pose(f / RATE); duck.updateMatrixWorld(true); servos.forEach((s, k) => { v3.copy(s.c); s.m.localToWorld(v3); SW[(f * NS + k) * 3] = v3.x; SW[(f * NS + k) * 3 + 1] = v3.y; SW[(f * NS + k) * 3 + 2] = v3.z; }); }
  const sw = (k, t) => { const f = clamp(t * RATE, 0, NF - 1.0001), i = Math.floor(f), u = f - i, o = (i * NS + k) * 3, n = o + NS * 3; return [lerp(SW[o], SW[n], u), lerp(SW[o + 1], SW[n + 1], u), lerp(SW[o + 2], SW[n + 2], u)]; };
  const swS = (k, t, h = .25) => { const s = [0, 0, 0]; let n = 0; for (let x = -h; x <= h + 1e-9; x += .02) { const p = sw(k, t + x); s[0] += p[0]; s[1] += p[1]; s[2] += p[2]; n++; } return s.map(v => v / n); };
  const swMean = k => { const s = [0, 0, 0]; for (let f = 0; f < NF; f++) for (let c = 0; c < 3; c++) s[c] += SW[(f * NS + k) * 3 + c] / NF; return s; };
  const add = (p, q) => [p[0] + q[0], p[1] + q[1], p[2] + q[2]];
  // which housing is the right ankle and the right knee: the one closest to that joint's axis in the first sample
  const anchorW = j => { const a = meta.follow_frames[0][j]; return [a[0] * U, a[1] * U + BELT, a[2] * U]; };
  const nearest = p => { let best = 0, bd = 1e9; for (let k = 0; k < NS; k++) { const d = Math.hypot(SW[k * 3] - p[0], SW[k * 3 + 1] - p[1], SW[k * 3 + 2] - p[2]); if (d < bd) { bd = d; best = k; } } return best; };
  const KA = nearest(anchorW(meta.follow.indexOf('right_ankle'))), KK = nearest(anchorW(meta.follow.indexOf('right_knee')));
  const KH = [...Array(NS).keys()].filter(k => k !== KA && k !== KK && SW[k * 3 + 2] > .3 && SW[k * 3 + 1] < 2.8).sort((a, b) => SW[a * 3 + 1] - SW[b * 3 + 1]).pop();
  const rank = [...Array(NS).keys()].sort((a, b) => SW[b * 3 + 1] - SW[a * 3 + 1]).reduce((r, k, i) => (r[k] = i, r), []);
  const AM = swMean(KA), KM = swMean(KK);
  // the knee servo sits under the thigh shells, so a false alarm tints the whole right thigh
  const kneeParts = bodyMeshes[servos[KK].body].filter(m => m !== servos[KK].m).map(m => { m.material = m.material.clone(); return { m, base: m.material.color.clone() }; });

  // right ankle: a see-through twin of the housing, with a motor and two gears inside
  const sA = servos[KA], ext = sA.box.getSize(new THREE.Vector3()).toArray(), mn = Math.min(...ext);
  const longAx = ext.indexOf(Math.max(...ext)), shortAx = ext.indexOf(mn), rotTo = i => i === 0 ? [0, 0, Math.PI / 2] : i === 2 ? [Math.PI / 2, 0, 0] : [0, 0, 0];
  const along = (i, d) => { const p = [0, 0, 0]; p[i] = d; return p; };
  const glassA = mesh(sA.geo, glass('#d6f2ff', .2), [0, 0, 0], { parent: bodyG[sA.body] });
  const xray = new THREE.Group(); bodyG[sA.body].add(xray); xray.position.copy(sA.c);
  const canMat = toon('#b9c0cc');
  mesh(new THREE.CylinderGeometry(mn * .3, mn * .3, ext[longAx] * .46, 28), canMat, along(longAx, -ext[longAx] * .16), { parent: xray, rot: rotTo(longAx) });
  const gear1 = mesh(new THREE.CylinderGeometry(mn * .26, mn * .26, mn * .16, 12), M.brass, add(along(longAx, ext[longAx] * .22), along(shortAx, mn * .12)), { parent: xray, rot: rotTo(shortAx) });
  const gear2 = mesh(new THREE.CylinderGeometry(mn * .15, mn * .15, mn * .16, 8), M.brass, add(along(longAx, ext[longAx] * .1), along(shortAx, -mn * .1)), { parent: xray, rot: rotTo(shortAx) });
  const lampA = mesh(new THREE.SphereGeometry(.06, 16, 10), flat('#5b606b'), [0, 0, 0]);
  const lampK = mesh(new THREE.SphereGeometry(.06, 16, 10), flat('#5b606b'), [0, 0, 0]);

  // one small "heat model" tag per servo: current in, heat out; it floats beside its servo, toward the camera
  const icon = canvasTex(256, 168, (g, w, hgt) => { g.fillStyle = '#fdfbf5'; g.fillRect(0, 0, w, hgt);
    g.strokeStyle = '#3cc8f0'; g.lineWidth = 12; g.lineJoin = 'round'; g.beginPath(); g.moveTo(22, 96); g.lineTo(60, 60); g.lineTo(78, 100); g.lineTo(112, 62); g.stroke();
    g.fillStyle = '#ff5a1f'; g.beginPath(); g.arc(186, 122, 26, 0, 7); g.fill(); g.fillRect(176, 30, 20, 92); g.strokeStyle = '#2a2d36'; g.lineWidth = 6; g.strokeRect(174, 26, 24, 74); });
  const tags = servos.map((_, k) => { const g = new THREE.Group(); S.add(g); rbox(.21, .145, .025, .03, M.card, [0, 0, 0], { parent: g, inkId: 'tag' + k }); mesh(new THREE.PlaneGeometry(.18, .118), flat('#fff', { map: icon }), [0, 0, .015], { parent: g, inkId: 'tag' + k }); g.visible = false;
    const dx = SW[k * 3] - .35, dz = SW[k * 3 + 2], n = Math.hypot(dx, dz) || 1; return { g, off: [dx / n * .26, .05, dz / n * .26 + .28] }; });

  // ---- a real temperature log on a stand (the next step); upright so it reads above the captions ----
  const log = new THREE.Group(); S.add(log); log.position.set(2.95, 0, .9); log.rotation.y = -.35;
  cyl(.035, .035, 1.05, M.steel, [0, .52, -.05], { parent: log }); cyl(.25, .28, .06, M.dark, [0, .03, -.05], { parent: log });
  const clip = new THREE.Group(); log.add(clip); clip.position.set(0, 1.75, 0); clip.rotation.x = Math.PI / 2; clip.scale.setScalar(1.3);
  const chart = canvasTex(512, 640, (g, w, hgt) => { g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, hgt); g.strokeStyle = '#d5d9e2'; g.lineWidth = 3; for (let y = 120; y < hgt; y += 80) { g.beginPath(); g.moveTo(40, y); g.lineTo(w - 40, y); g.stroke(); }
    g.lineWidth = 9; g.strokeStyle = '#ff5a1f'; g.beginPath(); for (let x = 40; x < w - 40; x += 8) g.lineTo(x, 520 - 300 * (1 - Math.exp(-(x - 40) / 150)) + Math.sin(x * .13) * 6); g.stroke();
    g.strokeStyle = '#3cc8f0'; g.beginPath(); for (let x = 40; x < w - 40; x += 8) g.lineTo(x, 300 + Math.sin(x * .05) * 40 + Math.sin(x * .21) * 12); g.stroke(); g.font = '800 48px Poppins'; g.fillStyle = '#2a2d36'; g.fillText('REAL LOG', 40, 80); });
  rbox(.9, .05, 1.2, .03, M.wood, [0, .025, 0], { parent: clip }); box(.78, .012, 1.0, toon('#fff', { map: chart }), [0, .056, .05], { parent: clip, inkId: 'paper' }); box(.32, .07, .1, M.steel, [0, .08, -.52], { parent: clip });

  // ---- heat (red-orange): leaves the ankle servo until its heat gets stuck, then circles inside the case ----
  const RQ = [...Array(300)].map((_, i) => { const r = rng(i * 131 + 7); return [r(), r(), r(), r(), r(), r()]; });
  const shut = t => ramp(t, C.trap - .3, C.trap + .15);
  const heatOn = t => ramp(t, C.ankle - .3, C.ankle + .3) * (1 - ramp(t, C.falsealarm - 1.2, C.falsealarm - .4));
  const heatF = (i, t) => {
    const q = RQ[i], on = heatOn(t); if (on <= 0) return null; const E = sw(KA, t), u = (q[0] + t / .9) % 1, born = t - u * .9;
    if (shut(born) <= q[3]) {           // escapes: up and out of the housing
      const sp = (q[1] - .5) * (.12 + Math.max(0, u - .35) * .5);
      return { p: [E[0] + sp, E[1] - .03 + u * .8, E[2] + (q[2] - .5) * .12 + .03], a: on * Math.min(1, u * 6) * (1 - u) };
    }
    const ang = q[0] * 6.283 + t * (2.2 + q[4] * 2) * (q[5] < .5 ? 1 : -1);  // stuck: circles inside the case
    return { p: [E[0] + .1 * Math.cos(ang) + (q[1] - .5) * .03, E[1] + .085 * Math.sin(ang) + (q[2] - .5) * .03, E[2] + (q[4] - .5) * .1 + .03], a: on * ramp(t, C.trap + q[3] * 2.5, C.trap + q[3] * 2.5 + .4) };
  };
  const heatD = new Dashes(70, heatF, { parent: S, color: '#ff5a26', w: .019, len: .065, max: .13 });

  // ---- current (cyan): down the right leg, hip to knee to ankle servo, just in front of the leg ----
  const curOn = t => ramp(t, C.current - .35, C.current + .1) * (1 - ramp(t, C.label - .7, C.label - .1));
  const curF = (i, t) => {
    const on = curOn(t); if (on <= 0) return null; const f = [0, 0, .3];
    const pts = [add(sw(KH, t), [0, .45, .3]), add(sw(KH, t), f), add(sw(KK, t), f), add(sw(KA, t), [0, .04, .26])];
    const seg = pts.slice(1).map((p, k) => Math.hypot(p[0] - pts[k][0], p[1] - pts[k][1], p[2] - pts[k][2])), tot = seg.reduce((a, b) => a + b);
    const u = (RQ[i][0] + t * .55) % 1; let s = u * tot, k = 0; while (k < 2 && s > seg[k]) { s -= seg[k]; k++; }
    const g = clamp(s / seg[k]); return { p: pts[k].map((v, c) => lerp(v, pts[k + 1][c], g)), a: on * Math.min(1, u * 8, (1 - u) * 8) };
  };
  const curD = new Dashes(24, curF, { parent: S, color: '#7fe3ff', w: .02, len: .06, max: .14 });

  // ---- thermometer reading as the ankle reports it (test-071: 21 degC at the fault, 26 degC at the alarm 660 s later) ----
  const reading = t => 21 + 5 * ramp(t, C.ankle, C.twentysix - .2, u => u);
  const heat = t => .9 * ramp(t, C.trap, C.hotter + .3);

  // ---- camera: one move per sentence, never stops, never cuts ----
  // shot(target, distance, yaw, pitch): the visible height is 2 d tan(fov/2), so framing is set by d alone.
  const shot = (t, tg, d, yaw, pitch, fov = 38, roll = 0) => { const y = yaw * Math.PI / 180, p = pitch * Math.PI / 180; return [t, [tg[0] + d * Math.sin(y) * Math.cos(p), tg[1] + d * Math.sin(p), tg[2] + d * Math.cos(y) * Math.cos(p)], tg, fov, roll]; };
  // Leg shots are framed on the middle of each servo's swing (it moves about 0.9 units fore and aft every step) and
  // wide enough that the whole swing stays in frame, so the camera can glide instead of chasing each step. The servo
  // sits at about 45 % height: above the captions (65 %), below the callouts (17 %).
  const ank = (d, fov) => { const s = 2 * d * Math.tan(fov * Math.PI / 360); return [AM[0] + .15, AM[1] - .05 * s, AM[2]]; };
  const kne = (d, fov) => { const s = 2 * d * Math.tan(fov * Math.PI / 360); return [KM[0] + .17, KM[1] - .06 * s, KM[2]]; };
  const BOT = [.4, 2.45, 0];
  const cam = cameraPath([
    shot(0, [.3, 2.5, -.2], 12.4, 14, 7), shot(C.count - .2, BOT, 11.0, 22, 6, 38, -1), shot(C.motors + .3, BOT, 10.2, 30, 7, 38, -1.5),
    shot(C.ankle + .3, ank(4.6, 36), 4.6, 18, 14, 36, 1), shot(C.trap + .3, ank(4.0, 35), 4.0, 10, 13, 35, 2),
    shot(C.thermo + .5, [-1.3, 1.15, -.35], 6.6, 20, 9), shot(C.nothing + .5, [TX + .2, 1.2, TZ], 3.4, 10, 6, 36, -1),
    shot(C.sixty + .2, [TX + .3, ty(60) - .2, TZ], 3.6, 16, 4, 36, 1), shot(C.cross1 + .3, [-.9, 2.35, -.5], 11.6, 8, 6),
    shot(C.model + .4, BOT, 10.4, 28, 8, 38, -1), shot(C.current + .3, [AM[0] + .2, 1.3, .7], 6.0, 20, 8, 37, 1),
    shot(C.hotter + .2, ank(4.1, 35), 4.1, 12, 14, 35, 2), shot(C.twentysix + .4, ank(4.6, 35), 4.6, 4, 15, 35),
    shot(C.label + .5, BOT, 11.2, 20, 7, 38, -1), shot(C.falsealarm - .2, kne(5.4, 36), 5.4, 16, 6, 36),
    shot(C.cross2, kne(4.9, 35), 4.9, 8, 8, 35, -1.5), shot(C.data + .2, [1.25, 2.1, .4], 11.4, 6, 9), shot(D, [1.0, 2.25, .2], 13.0, 10, 8)]);
  const followA = t => ramp(t, C.ankle - .8, C.ankle) * (1 - ramp(t, C.thermo - .2, C.thermo + .6)) + ramp(t, C.current - .6, C.current + .2) * (1 - ramp(t, C.twentysix + .3, C.label - .1));
  const followK = t => ramp(t, C.falsealarm - 1.2, C.falsealarm - .3) * (1 - ramp(t, C.ready - .5, C.ready + .3));
  const xr = t => t > C.ankle - .25 && t < C.label + .6;   // the ankle housing is see-through for the heat story

  F.at = t => {
    pose(t);
    beltTex.offset.x = (t * BELTV / BL * 6) % 1;
    // the 15 servos light up in turn, top to bottom, on "fifteen"
    servos.forEach(({ mat }, k) => mat.color.copy(SERVO).lerp(YEL, .9 * pulse(t, C.count + rank[k] * .055, C.count + rank[k] * .055 + .6, .08, .3)));
    tags.forEach(({ g, off }, k) => { const s0 = C.model + rank[k] * .035, kk = prog(t, s0, s0 + .3) * (1 - ramp(t, C.falsealarm - .9, C.falsealarm - .5)); g.visible = t > s0 && kk > 0; g.position.set(...add(sw(k, t), off)); g.scale.setScalar(Math.max(.001, t < s0 + .3 ? back(kk) : kk)); });
    // the ankle: see-through housing, the motor heats, the gears turn
    const see = xr(t); sA.m.visible = !see; glassA.visible = see; xray.visible = see;
    canMat.color.set('#b9c0cc').lerp(HEAT, heat(t)); gear1.rotation.y = t * 7; gear2.rotation.y = -t * 12;
    glassA.material.color.set('#d6f2ff').lerp(HEAT, heat(t) * .8); glassA.material.opacity = .2 + .28 * heat(t);   // the housing glows as it heats
    const blink = (a, b, hz) => t > a && t < b && Math.sin((t - a) * hz * 6.283) > -.2;
    lampA.position.set(...add(sw(KA, t), [0, .26, .16])); lampA.material.color.set(blink(C.alarm, D + 1, 2.2) ? '#43d65a' : '#5b606b');
    const fk = [0, .35, .7, 1.25, 1.5, 2.1, 2.45, 2.9, 3.5, 3.8, 4.4].some(o => t > C.falsealarm + o && t < C.falsealarm + o + .16) && t < C.ready - .4;
    lampK.position.set(...add(sw(KK, t), [0, .26, .16])); lampK.material.color.set(fk ? '#ff3b2a' : '#5b606b'); if (fk) servos[KK].mat.color.lerp(RED, .75);
    kneeParts.forEach(({ m, base }) => m.material.color.copy(base).lerp(RED, fk ? .55 : 0));
    // thermometer
    const r = reading(t), top = ty(r); liquid.scale.y = top - .62; liquid.position.y = (top + .62) / 2;
    bell.rotation.z = .12 * Math.sin(t * 9) * pulse(t, C.plain, C.sixty + .8, .1, .4) * Math.exp(-Math.max(0, t - C.plain) * .9);
    // the log drops in on "data"
    const dd = prog(t, C.data - .45, C.data), af = t - C.data; log.visible = t > C.data - .45; log.position.y = 2.6 * (1 - dd * dd) + (af > 0 ? Math.abs(Math.sin(af * 12)) * Math.exp(-af * 8) * .06 : 0);
    // camera, gliding after the servo during the close-ups (a 0.5 s mean, so it follows the walk, not each step)
    const v = cam(t), wa = followA(t) * .8, wk = followK(t) * .8, As = swS(KA, t), Ks = swS(KK, t);
    for (let c = 0; c < 3; c++) { const dlt = (As[c] - AM[c]) * wa + (Ks[c] - KM[c]) * wk; v[c] += dlt; v[c + 3] += dlt; }
    const sh = (x, p, k) => t > x ? p * Math.exp(-(t - x) * k) : 0; F.look(v, t, sh(C.trap, .004, 8) + sh(C.data, .02, 8));
    heatD.update(t); curD.update(t);
    F.draw();

    // ---- words on screen ----
    const kn = sw(KK, t);
    F.callout('SIMULATION', t, .15, C.count - .25, { color: '#ffc81e' });
    F.callout('15 MOTORS', t, C.count, C.ankle - .45, { color: '#ffc81e', size: 92 });
    F.callout('HEAT STUCK', t, C.trap, C.thermo + .2, { color: '#ff5a45' });
    F.callout(`${Math.round(r)} °C`, t, C.thermo + .2, C.plain - .1, { color: '#ffc81e', size: 84, sub: 'ankle thermometer' });
    F.callout('ALARM AT 60 °C', t, C.sixty - .1, C.eleven - .2, { color: '#ffc81e', size: 66 });
    F.callout('11 / 150', t, C.eleven, C.model - .35, { color: '#ffc81e', size: 96, sub: 'faults caught' }); F.icon('cross', t, C.cross1, C.model - .35, { at: [TX + .62, ty(60), TZ + .05], size: 130 });
    F.callout('1 HEAT MODEL', t, C.model, C.current - .35, { color: '#ffc81e', sub: 'per motor' });
    F.callout('current in', t, C.current, C.hotter - .3, { at: add(kn, [-.15, .35, .3]), color: '#7fe3ff', size: 56 });
    // the heat check: what the model expects against what the ankle makes
    const bA = pulse(t, C.current - .2, C.twentysix + .9, .2, .25);
    if (bA > 0) { const g = F.g, k = W / 1080, x0 = W * .73, y0 = H * .25, bh = H * .17, bw = 64 * k, real = .38 + .17 * ramp(t, C.current - .2, C.current + .8) + .29 * ramp(t, C.hotter - .4, C.hotter + .5), exp = .55;
      g.save(); g.globalAlpha = bA * .85; g.fillStyle = '#1d2029'; g.beginPath(); g.roundRect(x0 - 40 * k, y0 - 40 * k, 2 * bw + 130 * k, bh + 140 * k, 26 * k); g.fill();
      g.globalAlpha = bA; for (const [i, lvl, col] of [[0, exp, null], [1, real, '#ff5a1f']]) { const x = x0 + i * (bw + 50 * k); g.fillStyle = '#3a3e4a'; g.fillRect(x, y0, bw, bh); if (col) { g.fillStyle = col; g.fillRect(x, y0 + bh * (1 - lvl), bw, bh * lvl); } g.strokeStyle = '#fff'; g.lineWidth = 5 * k; g.strokeRect(x, y0, bw, bh); }
      g.setLineDash([14 * k, 10 * k]); g.lineWidth = 6 * k; g.beginPath(); g.moveTo(x0 - 14 * k, y0 + bh * (1 - exp)); g.lineTo(x0 + 2 * bw + 64 * k, y0 + bh * (1 - exp)); g.stroke(); g.restore();
      F.text('model', x0 + bw / 2, y0 + bh + 48 * k, 36, '#fff', { a: bA }); F.text('real', x0 + bw * 1.5 + 50 * k, y0 + bh + 48 * k, 36, '#ff8a4a', { a: bA }); }
    F.callout('TOO HOT', t, C.hotter, C.alarm - .05, { color: '#ff5a45' });
    F.callout('ALARM', t, C.alarm, C.twentysix - .1, { color: '#7dea6b' });
    F.icon('check', t, C.alarm, C.label - .25, { x: .5, y: .275, size: 100 });
    F.callout('still 26 °C', t, C.twentysix, C.label - .25, { color: '#ffc81e', size: 76, sub: '11 min after the fault' });
    F.callout('MODEL-BASED', t, C.label, C.falsealarm - .6, { color: '#7dea6b', size: 84, sub: 'DETECTOR' });
    F.callout('90 / 150', t, C.ninety, C.falsealarm - .6, { color: '#ffc81e', size: 96, y: .27, sub: 'faults caught' }); F.icon('check', t, C.ninety + .25, C.falsealarm - .6, { x: .5, y: .39, size: 120 });
    F.callout('20 FALSE ALARMS', t, C.falsealarm, C.ready - .45, { color: '#ff5a45', size: 76, sub: 'in 12 hours' });
    F.callout('limit: 1 every 2 h', t, C.limit, C.ready - .45, { color: '#ffc81e', size: 60, y: .28 }); F.icon('cross', t, C.cross2, C.ready - .45, { at: add(kn, [.3, -.15, .35]), size: 130 });
    F.callout('NOT READY YET', t, C.ready, C.data - .2, { color: '#ff5a45' });
    F.callout('NEXT: REAL DATA', t, C.data, D + 1, { color: '#7fe3ff', size: 70 });
    F.callout('simulation · heat values assumed', t, C.end - .3, D + 1, { color: '#ffc81e', size: 40, y: .235 });
    // credit for the duck meshes (CC BY-NC-SA 4.0 asks for the author, the licence and a note that they were changed)
    const cr = Math.max(pulse(t, 0, C.count - .2, .01, .3), ramp(t, C.end - .3, C.end + .2));
    if (cr > 0) { F.text('Microduck model: Pollen Robotics, CC BY-NC-SA 4.0, simplified', W / 2, H * .045, 31, '#fff', { a: cr, weight: 600 }); F.text('github.com/pollen-robotics/microduck_rl', W / 2, H * .075, 28, '#e4e0ee', { a: cr, weight: 500 }); }
    F.captions(T.words, t);
  };
  return F;
}
