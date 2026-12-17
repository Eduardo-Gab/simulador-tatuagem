const cv = document.getElementById("cv"), ctx = cv.getContext("2d");
const $ = id => document.getElementById(id);
const off = document.createElement("canvas"); off.width = 800; off.height = 600;
const octx = off.getContext("2d");

const arms = [], tats = [];   // arms: {img,url,G,T,t} cada foto de braço tem sua guia, posição e a tattoo escolhida (t)
let cur = -1, arm = null, tat = null, G = null, T = null, flat = null, fk = "", mode = "arm";
let ptrs = new Map(), gm = null, g = null, pinch = null;
const L = 180, MAX_ARMS = 4, MAX_TATS = 6;
const clampW = w => Math.max(24, Math.min(900, w));
const scale = () => 800 / cv.getBoundingClientRect().width;
const R = () => Math.max(18, 14 * scale());
const newState = () => ({ G: { x: 400, y: 300, r: 140, rot: 0 }, T: { a: 0, b: 0, w: 210, rot: 0 } });

const readImg = (file, cb) => {
  const url = URL.createObjectURL(file), img = new Image();
  img.onload = () => cb(img, url);
  img.src = url;
};
$("armFile").onchange = e => {
  [...e.target.files].slice(0, MAX_ARMS - arms.length).forEach(f => readImg(f, (img, url) => {
    arms.push({ img, url, ...newState(), t: tats.length ? 0 : -1 });
    selectArm(arms.length - 1); setMode("arm");
  }));
  e.target.value = "";
};
$("tatFile").onchange = e => {
  [...e.target.files].slice(0, MAX_TATS - tats.length).forEach(f => readImg(f, (img, url) => {
    tats.push({ img, url });
    const a = arms[cur];
    if (a && a.t < 0) a.t = tats.length - 1;
    selectArm(cur);
    if (a) setMode("tat");
  }));
  e.target.value = "";
};
$("size").oninput = () => { if (T) { T.w = $("size").value * 3; draw(); } };
$("rot").oninput = () => { if (T) { T.rot = $("rot").value * Math.PI / 180; draw(); } };
$("opa").oninput = () => draw();
$("modeArm").onclick = () => setMode("arm");
$("modeTat").onclick = () => setMode("tat");

function selectArm(i) {
  cur = i;
  const a = arms[i];
  arm = a ? a.img : null; G = a ? a.G : null; T = a ? a.T : null;
  tat = a && a.t >= 0 ? tats[a.t].img : null;
  if (T) sync();
  renderThumbs(); draw();
}
function pickTat(i) { if (arms[cur]) { arms[cur].t = i; selectArm(cur); setMode("tat"); } }
function delArm(i) {
  arms.splice(i, 1);
  if (i < cur) cur--; else if (cur >= arms.length) cur = arms.length - 1;
  selectArm(cur);
}
function delTat(i) {
  tats.splice(i, 1); flat = null;
  arms.forEach(a => { if (a.t === i) a.t = tats.length ? 0 : -1; else if (a.t > i) a.t--; });
  selectArm(cur);
}
function renderThumbs() {
  const mk = (box, items, sel, pick, del) => {
    box.innerHTML = "";
    items.forEach((it, i) => {
      const d = document.createElement("div"); d.className = "thumb" + (i === sel ? " sel" : "");
      const im = new Image(); im.src = it.url; im.onclick = () => pick(i);
      const x = document.createElement("button"); x.type = "button"; x.textContent = "×";
      x.onclick = e => { e.stopPropagation(); del(i); };
      d.append(im, x); box.append(d);
    });
  };
  mk($("armThumbs"), arms, cur, selectArm, delArm);
  mk($("tatThumbs"), tats, arms[cur] ? arms[cur].t : -1, pickTat, delTat);
}

function setMode(m) {
  mode = m;
  $("modeArm").style.opacity = m === "arm" ? 1 : 0.45;
  $("modeTat").style.opacity = m === "tat" ? 1 : 0.45;
  draw();
}
function sync() {
  $("size").value = Math.round(T.w / 3);
  $("rot").value = Math.round(((T.rot * 180 / Math.PI) % 360 + 540) % 360 - 180);
}

function getFlat() {  // tattoo "achatada" já escalada e girada; depois é enrolada no cilindro
  const k = T.w + "|" + T.rot + "|" + arms[cur].t;
  if (flat && fk === k) return flat;
  const w = T.w, h = w * tat.height / tat.width;
  const c = Math.abs(Math.cos(T.rot)), s = Math.abs(Math.sin(T.rot));
  const cw = Math.ceil(w * c + h * s), ch = Math.ceil(w * s + h * c);
  flat = document.createElement("canvas"); flat.width = cw; flat.height = ch;
  const f = flat.getContext("2d");
  f.translate(cw / 2, ch / 2); f.rotate(T.rot); f.drawImage(tat, -w / 2, -h / 2, w, h);
  fk = k; return flat;
}

function renderTat() {
  const f = getFlat(), STEP = 2;
  octx.clearRect(0, 0, 800, 600);
  octx.save();
  octx.translate(G.x, G.y); octx.rotate(G.rot);
  for (let i = 0; i < f.width; i += STEP) {
    const sw = Math.min(STEP, f.width - i);
    const t1 = (T.a + i - f.width / 2) / G.r, t2 = (T.a + i + sw - f.width / 2) / G.r;
    if (t1 < -Math.PI / 2 || t2 > Math.PI / 2) continue;
    const x1 = G.r * Math.sin(t1), x2 = G.r * Math.sin(t2);
    octx.drawImage(f, i, 0, sw, f.height, x1, T.b - f.height / 2, x2 - x1 + 0.6, f.height);
  }
  octx.restore();
  ctx.save();
  ctx.globalAlpha = $("opa").value / 100;
  ctx.globalCompositeOperation = $("mul").checked ? "multiply" : "source-over";
  ctx.drawImage(off, 0, 0);
  ctx.restore();
}

function drawGuide() {
  const r = R() * 0.6;
  ctx.save();
  ctx.translate(G.x, G.y); ctx.rotate(G.rot);
  ctx.shadowColor = "#000"; ctx.shadowBlur = 4;
  ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5 * scale();
  ctx.setLineDash([10, 7]);
  [-G.r, G.r].forEach(x => { ctx.beginPath(); ctx.moveTo(x, -450); ctx.lineTo(x, 450); ctx.stroke(); });
  ctx.globalAlpha = 0.5; ctx.beginPath(); ctx.moveTo(0, -450); ctx.lineTo(0, 450); ctx.stroke();
  ctx.globalAlpha = 1; ctx.setLineDash([]);
  const dot = (x, y, c) => { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.stroke(); };
  dot(-G.r, 0, "#e5484d"); dot(G.r, 0, "#e5484d"); dot(0, -L, "#3b82f6");
  ctx.restore();
}

function draw(ui = true) {
  ctx.fillStyle = "#222"; ctx.fillRect(0, 0, 800, 600);
  if (arm) {
    const k = Math.min(800 / arm.width, 600 / arm.height);
    ctx.drawImage(arm, (800 - arm.width * k) / 2, (600 - arm.height * k) / 2, arm.width * k, arm.height * k);
  } else {
    ctx.fillStyle = "#777"; ctx.font = "22px sans-serif"; ctx.textAlign = "center";
    ctx.fillText("Envie a foto do seu braço", 400, 300);
  }
  if (tat) renderTat();
  if (ui && arm && mode === "arm") drawGuide();
}

const pos = e => {
  const b = cv.getBoundingClientRect();
  return { x: (e.clientX - b.left) * 800 / b.width, y: (e.clientY - b.top) * 600 / b.height };
};
const toG = p => {
  const dx = p.x - G.x, dy = p.y - G.y, c = Math.cos(G.rot), s = Math.sin(G.rot);
  return { x: dx * c + dy * s, y: -dx * s + dy * c };
};
const arcAt = x => G.r * Math.asin(Math.max(-0.98, Math.min(0.98, x / G.r)));

cv.addEventListener("pointerdown", e => {
  if (!arm) return;
  cv.setPointerCapture(e.pointerId);
  const p = pos(e); ptrs.set(e.pointerId, p);
  if (ptrs.size === 2) {
    gm = null;
    if (tat && mode === "tat") {
      const [a, b] = [...ptrs.values()];
      pinch = { d0: Math.hypot(b.x - a.x, b.y - a.y) || 1, a0: Math.atan2(b.y - a.y, b.x - a.x), w0: T.w, r0: T.rot };
    }
    return;
  }
  const l = toG(p), rad = R() * 1.2;
  if (mode === "arm") {
    if (Math.hypot(l.x, l.y + L) < rad) gm = "rot";
    else if (Math.hypot(Math.abs(l.x) - G.r, l.y) < rad) gm = "r";
    else if (Math.abs(l.x) < G.r) { gm = "move"; g = { dx: G.x - p.x, dy: G.y - p.y }; }
    else gm = null;
  } else if (tat) {
    gm = "t"; g = { a0: T.a, b0: T.b, pa: arcAt(l.x), pb: l.y };
  }
});

cv.addEventListener("pointermove", e => {
  if (!ptrs.has(e.pointerId)) return;
  const p = pos(e); ptrs.set(e.pointerId, p);
  if (ptrs.size === 2 && pinch) {
    const [a, b] = [...ptrs.values()];
    T.w = clampW(pinch.w0 * Math.hypot(b.x - a.x, b.y - a.y) / pinch.d0);
    T.rot = pinch.r0 + Math.atan2(b.y - a.y, b.x - a.x) - pinch.a0;
    sync();
  } else if (gm === "t") {
    const l = toG(p);
    T.a = g.a0 + arcAt(l.x) - g.pa; T.b = g.b0 + l.y - g.pb;
  } else if (gm === "move") { G.x = p.x + g.dx; G.y = p.y + g.dy; }
  else if (gm === "r") G.r = Math.max(30, Math.min(700, Math.abs(toG(p).x)));
  else if (gm === "rot") G.rot = Math.atan2(p.x - G.x, -(p.y - G.y));
  else return;
  draw();
});

const end = e => { ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null; if (!ptrs.size) gm = null; };
cv.addEventListener("pointerup", end);
cv.addEventListener("pointercancel", end);
cv.addEventListener("wheel", e => {
  if (!tat) return;
  e.preventDefault();
  T.w = clampW(T.w * Math.exp(-e.deltaY * 0.001)); sync(); draw();
}, { passive: false });
cv.style.touchAction = "none";

function exportAll() {  // uma imagem por foto de braço que tenha tattoo escolhida, sem as guias
  const keep = cur, out = [];
  arms.forEach((a, i) => { if (a.t >= 0) { selectArm(i); draw(false); out.push(cv.toDataURL("image/jpeg", 0.88)); } });
  selectArm(keep);
  return out;
}

$("send").onclick = async () => {
  const msg = $("msg");
  if (!arms.length || !tats.length) { msg.textContent = "Envie pelo menos uma foto do braço e uma arte da tattoo."; return; }
  const images = exportAll();
  if (!images.length) { msg.textContent = "Escolha uma tattoo para pelo menos uma foto de braço."; return; }
  msg.textContent = "Enviando…"; $("send").disabled = true;
  try {
    const r = await fetch(`/t/${SLUG}/enviar`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("cname").value, whatsapp: $("cwpp").value, description: $("cdesc").value, images })
    });
    const d = await r.json();
    msg.textContent = d.ok ? "Pedido enviado! O tatuador vai te chamar no WhatsApp." : d.error;
  } catch { msg.textContent = "Erro de conexão. Tente de novo."; }
  $("send").disabled = false;
};
renderThumbs(); setMode("arm");
