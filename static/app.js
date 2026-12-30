"use strict";
/* SENTRA frontend — vanilla JS, no CDN, works offline against server.py */
const $ = (s, el=document) => el.querySelector(s);
const $$ = (s, el=document) => [...el.querySelectorAll(s)];
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const SENSOR_ORDER = ["vibration_mm_s","bearing_temp_c","motor_current_a","pressure_bar",
  "rpm","acoustic_db","oil_quality_pct","load_pct"];
const SENSOR_LABEL = {vibration_mm_s:["Vibration","mm/s",2],bearing_temp_c:["Bearing Temp","°C",1],
  motor_current_a:["Motor Current","A",1],pressure_bar:["Pressure","bar",2],rpm:["Speed","rpm",0],
  acoustic_db:["Acoustic Noise","dB",1],oil_quality_pct:["Oil Quality","%",0],load_pct:["Load","%",0]};

const state = {
  machines: [], selectedId: "P-02", detail: null, alerts: [],
  motion: !reducedMotion, mouseX: innerWidth/2, mouseY: innerHeight/2,
  rotY: 0.5, rotX: 0.12, targetRotY: 0.5, targetRotX: 0.12,
  trail: [], form: "rotating", backendOk: true,
};

/* ---------------- loader ---------------- */
(function loader(){
  const el = $("#loader"), path = $("#loaderPath"), sq = $("#loaderSq");
  const len = path.getTotalLength();
  path.style.strokeDasharray = "4 6";
  const t0 = performance.now(), dur = reducedMotion ? 60 : 1150;
  (function step(now){
    const f = Math.min(1, (now - t0) / dur);
    const p = path.getPointAtLength(len * f);
    sq.setAttribute("x", p.x - 6); sq.setAttribute("y", p.y - 6);
    if (f < 1) requestAnimationFrame(step);
    else setTimeout(() => el.classList.add("done"), 120);
  })(t0);
  el.addEventListener("click", () => el.classList.add("done"));
})();

/* ---------------- menu ---------------- */
const overlay = $("#menuOverlay"), menuBtn = $("#menuBtn");
function setMenu(open){
  overlay.hidden = !open;
  menuBtn.setAttribute("aria-expanded", String(open));
  document.body.style.overflow = open ? "hidden" : "";
}
menuBtn.addEventListener("click", () => setMenu(true));
$("#menuClose").addEventListener("click", () => setMenu(false));
overlay.addEventListener("click", e => { if (e.target === overlay) setMenu(false); });
$$(".menu-links a").forEach(a => a.addEventListener("click", () => setMenu(false)));
addEventListener("keydown", e => { if (e.key === "Escape") setMenu(false); });

/* ---------------- motion capture toggle + coordinate trail ---------------- */
const motionBtn = $("#motionToggle"), coordTag = $("#coordTag"), coordText = $("#coordText");
function syncMotionBtn(){
  motionBtn.classList.toggle("is-on", state.motion);
  motionBtn.setAttribute("aria-pressed", String(state.motion));
  if (!state.motion){ coordTag.classList.remove("show"); state.trail = []; }
}
motionBtn.addEventListener("click", () => { state.motion = !state.motion; syncMotionBtn(); });
syncMotionBtn();

addEventListener("pointermove", e => {
  state.mouseX = e.clientX; state.mouseY = e.clientY;
  if (!state.motion) return;
  state.targetRotY = 0.5 + (e.clientX / innerWidth - 0.5) * 1.7;
  state.targetRotX = 0.12 + (e.clientY / innerHeight - 0.5) * 0.55;
  state.trail.push({x: e.clientX, y: e.clientY, t: performance.now()});
  if (state.trail.length > 90) state.trail.shift();
  coordText.textContent = `x: ${Math.round(e.clientX)}  y: ${Math.round(e.clientY)}`;
  coordTag.style.left = (e.clientX + 16) + "px";
  coordTag.style.top = (e.clientY - 8) + "px";
  coordTag.classList.add("show");
});

const trailCtx = $("#trailCanvas").getContext("2d");
function sizeTrail(){
  const c = $("#trailCanvas");
  c.width = innerWidth; c.height = innerHeight;
}
addEventListener("resize", sizeTrail); sizeTrail();

function drawTrail(now){
  const c = trailCtx;
  c.clearRect(0, 0, innerWidth, innerHeight);
  if (!state.motion) return;
  /* anchored dotted curves to the hero machine, like the reference video */
  const hero = $("#hero").getBoundingClientRect();
  if (hero.bottom > 80 && hero.top < innerHeight){
    const stage = $("#heroStage").getBoundingClientRect();
    const cx = stage.left + stage.width/2, cy = stage.top + stage.height/2;
    const anchors = [[0.07,0.16],[0.90,0.09],[0.16,0.90]];
    c.save();
    c.strokeStyle = "rgba(26,26,26,.55)"; c.lineWidth = 1; c.setLineDash([2,5]);
    c.font = "11px Consolas, monospace"; c.fillStyle = "#1a1a1a";
    for (const [fx, fy] of anchors){
      const ax = fx*innerWidth, ay = fy*innerHeight;
      c.beginPath(); c.moveTo(ax, ay);
      c.quadraticCurveTo((ax+cx)/2, Math.min(ay,cy)-70, cx, cy); c.stroke();
      c.setLineDash([]); c.strokeStyle = "#f59e0b"; c.lineWidth = 2;
      c.strokeRect(ax-6, ay-6, 12, 12);
      c.setLineDash([2,5]); c.strokeStyle = "rgba(26,26,26,.55)"; c.lineWidth = 1;
      c.fillText(`x: ${Math.round(ax)}  y: ${Math.round(ay)}`, ax+12, ay+4);
    }
    c.restore();
  }
  /* mouse trail */
  state.trail = state.trail.filter(p => now - p.t < 1400);
  if (state.trail.length > 2){
    c.save();
    c.strokeStyle = "rgba(26,26,26,.6)"; c.lineWidth = 1; c.setLineDash([2,5]);
    c.beginPath();
    state.trail.forEach((p,i) => i ? c.lineTo(p.x,p.y) : c.moveTo(p.x,p.y));
    c.stroke(); c.restore();
  }
}

/* ---------------- wireframe machine drawing ---------------- */
function proj(x, y, z, rotY, rotX){
  /* rotate around Y then X, weak perspective */
  const cy = Math.cos(rotY), sy = Math.sin(rotY);
  let X = x*cy + z*sy, Z = -x*sy + z*cy;
  const cx = Math.cos(rotX), sx = Math.sin(rotX);
  let Y = y*cx - Z*sx; Z = y*sx + Z*cx;
  const s = 620 / (620 + Z);
  return [X*s, Y*s];
}
function line3(c, pts, rotY, rotX){
  c.beginPath();
  pts.forEach(([x,y,z], i) => {
    const [px,py] = proj(x,y,z,rotY,rotX);
    i ? c.lineTo(px,py) : c.moveTo(px,py);
  });
  c.stroke();
}
function ring3(c, cx, R, rotY, rotX, seg=44){
  const pts = [];
  for (let i=0;i<=seg;i++){
    const a = i/seg*Math.PI*2;
    pts.push([cx, Math.cos(a)*R, Math.sin(a)*R]);
  }
  line3(c, pts, rotY, rotX);
}
function drawMotor(c, w, h, rotY, rotX, color, phase, shake){
  c.save();
  c.translate(w/2 + (Math.random()-.5)*shake, h/2 + (Math.random()-.5)*shake);
  const S = Math.min(w,h)/340; c.scale(S,S);
  c.strokeStyle = color; c.lineWidth = 1.05/S*0.9; c.globalAlpha = 0.92;
  const R = 92, x0 = -128, x1 = 92;               /* main cylindrical body */
  for (let x=x0; x<=x1; x+=22) ring3(c, x, R, rotY, rotX);          /* cooling-fin rings */
  for (let i=0;i<28;i++){                                            /* longitudinal fins */
    const a = i/28*Math.PI*2 + phase*0.15;
    line3(c, [[x0,Math.cos(a)*R,Math.sin(a)*R],[x1,Math.cos(a)*R,Math.sin(a)*R]], rotY, rotX);
  }
  ring3(c, x0-16, R*0.86, rotY, rotX); ring3(c, x0-30, R*0.7, rotY, rotX);  /* fan cover */
  for (let i=0;i<12;i++){
    const a = i/12*Math.PI*2;
    line3(c, [[x0,Math.cos(a)*R,Math.sin(a)*R],[x0-30,Math.cos(a)*R*0.7,Math.sin(a)*R*0.7]], rotY, rotX);
  }
  ring3(c, x1+22, R*0.55, rotY, rotX);                               /* front flange */
  for (let i=0;i<16;i++){
    const a = i/16*Math.PI*2;
    line3(c, [[x1,Math.cos(a)*R,Math.sin(a)*R],[x1+22,Math.cos(a)*R*0.55,Math.sin(a)*R*0.55]], rotY, rotX);
  }
  /* shaft */
  for (const r of [13, 9]) ring3(c, x1+78, r, rotY, rotX, 24);
  for (let i=0;i<8;i++){
    const a = i/8*Math.PI*2 + phase;
    line3(c, [[x1+22,Math.cos(a)*13,Math.sin(a)*13],[x1+78,Math.cos(a)*13,Math.sin(a)*13]], rotY, rotX);
  }
  /* terminal box on top */
  const bx=-40, by=-R-34, bw=86, bh=36, bd=58;
  const corners = [[bx,by,-bd/2],[bx+bw,by,-bd/2],[bx+bw,by+ bh,-bd/2],[bx,by+bh,-bd/2],
                   [bx,by,bd/2],[bx+bw,by,bd/2],[bx+bw,by+bh,bd/2],[bx,by+bh,bd/2]];
  [[0,1,2,3,0],[4,5,6,7,4],[0,4],[1,5],[2,6],[3,7]].forEach(edge =>
    line3(c, edge.map(i=>corners[i]), rotY, rotX));
  /* base feet */
  for (const fx of [-96, 58]){
    line3(c, [[fx,R*0.82,-52],[fx,R+38,-52],[fx+34,R+38,-52],[fx+34,R*0.82,-52]], rotY, rotX);
    line3(c, [[fx,R*0.82,52],[fx,R+38,52],[fx+34,R+38,52],[fx+34,R*0.82,52]], rotY, rotX);
    line3(c, [[fx,R+38,-52],[fx,R+38,52]], rotY, rotX);
    line3(c, [[fx+34,R+38,-52],[fx+34,R+38,52]], rotY, rotX);
  }
  line3(c, [[-118,R+38,-58],[104,R+38,-58],[104,R+38,58],[-118,R+38,58],[-118,R+38,-58]], rotY, rotX);
  c.restore();
}
function drawPump(c, w, h, rotY, rotX, color, phase, shake){
  c.save();
  c.translate(w/2 + (Math.random()-.5)*shake, h/2 + (Math.random()-.5)*shake);
  const S = Math.min(w,h)/340; c.scale(S,S);
  c.strokeStyle = color; c.lineWidth = 1.0; c.globalAlpha = 0.92;
  /* volute casing: spiral-ish rings facing viewer, offset in x */
  for (let k=0;k<5;k++){
    const R = 58 + k*17, pts=[];
    for (let i=0;i<=52;i++){
      const a = i/52*Math.PI*2, rr = R + Math.sin(a+phase*0.4)*7;
      pts.push([-86 + k*10, Math.cos(a)*rr, Math.sin(a)*rr]);
    }
    line3(c, pts, rotY, rotX);
  }
  for (let i=0;i<16;i++){ /* radial ribs */
    const a = i/16*Math.PI*2;
    line3(c, [[-86,Math.cos(a)*58,Math.sin(a)*58],[-46,Math.cos(a)*126,Math.sin(a)*126]], rotY, rotX);
  }
  /* discharge pipe going up */
  for (const px of [-108,-64]){
    line3(c, [[px,-96,-24],[px,-168,-24]], rotY, rotX);
    line3(c, [[px,-96,24],[px,-168,24]], rotY, rotX);
  }
  line3(c, [[-112,-168,-28],[-60,-168,-28],[-60,-168,28],[-112,-168,28],[-112,-168,-28]], rotY, rotX);
  /* suction pipe toward viewer-left */
  ring3(c, -150, 40, rotY, rotX, 30); ring3(c, -118, 40, rotY, rotX, 30);
  /* motor behind (smaller cylinder) */
  const R=66;
  for (let x=6;x<=118;x+=20) ring3(c, x, R, rotY, rotX);
  for (let i=0;i<20;i++){
    const a=i/20*Math.PI*2+phase*0.15;
    line3(c, [[6,Math.cos(a)*R,Math.sin(a)*R],[118,Math.cos(a)*R,Math.sin(a)*R]], rotY, rotX);
  }
  line3(c, [[-140,140,-56],[140,140,-56],[140,140,56],[-140,140,56],[-140,140,-56]], rotY, rotX);
  c.restore();
}
function drawTwin(c, w, h, rotY, rotX, color, phase){
  c.save();
  c.translate(w/2, h/2);
  const S = Math.min(w,h)/330; c.scale(S,S);
  c.strokeStyle = color; c.lineWidth = 1.0; c.globalAlpha = 0.92;
  const R = 104;
  for (let i=0;i<9;i++){ /* latitude rings of the sensor sphere */
    const lat = -Math.PI/2 + i/8*Math.PI, rr = Math.cos(lat)*R, y = Math.sin(lat)*R, pts=[];
    for (let j=0;j<=44;j++){ const a=j/44*Math.PI*2; pts.push([Math.cos(a)*rr, y, Math.sin(a)*rr]); }
    line3(c, pts, rotY, rotX);
  }
  for (let i=0;i<12;i++){ /* longitude rings */
    const lon = i/12*Math.PI, pts=[];
    for (let j=0;j<=44;j++){
      const a=j/44*Math.PI*2;
      pts.push([Math.cos(a)*R*Math.cos(lon), Math.sin(a)*R, Math.cos(a)*R*Math.sin(lon)]);
    }
    line3(c, pts, rotY, rotX);
  }
  /* orbiting sensor nodes */
  for (let i=0;i<6;i++){
    const a = phase*0.7 + i/6*Math.PI*2;
    const [px,py] = proj(Math.cos(a)*152, Math.sin(a*2)*36, Math.sin(a)*152, rotY, rotX);
    c.beginPath(); c.arc(px,py,5,0,Math.PI*2);
    c.fillStyle = i===0 ? "#ed1c24" : color; c.fill();
    const [qx,qy] = proj(Math.cos(a)*R*0.72, Math.sin(a*2)*24, Math.sin(a)*R*0.72, rotY, rotX);
    c.save(); c.setLineDash([2,4]); c.beginPath(); c.moveTo(px,py); c.lineTo(qx,qy); c.stroke(); c.restore();
  }
  /* gauge arc under sphere */
  c.save(); c.strokeStyle = "#ed1c24"; c.lineWidth = 5;
  c.beginPath(); c.arc(0, 6, 138, Math.PI*0.78, Math.PI*(0.78 + 0.55*(0.5+0.5*Math.sin(phase*0.8)))); c.stroke();
  c.restore();
  c.restore();
}

/* ---------------- animation loop (hero / inset / showcase) ---------------- */
const heroCtx = $("#heroCanvas").getContext("2d");
const insetCtx = $("#insetCanvas").getContext("2d");
const showCtx = $("#showcaseCanvas").getContext("2d");
let phase = 0;
function selectedMachine(){
  return state.machines.find(m => m.id === state.selectedId) || state.machines[0];
}
function animate(now){
  phase += reducedMotion ? 0 : 0.016;
  /* ease rotation toward mouse target (motion capture) or slow auto-spin */
  if (state.motion){
    state.rotY += (state.targetRotY - state.rotY) * 0.045;
    state.rotX += (state.targetRotX - state.rotX) * 0.045;
  } else if (!reducedMotion){
    state.rotY += 0.0035;
  }
  const m = selectedMachine();
  const vib = m ? m.readings.vibration_mm_s : 1.8;
  const shake = Math.min(9, Math.max(0, (vib - 2.2)) * 1.5); /* real vibration -> visible shake */

  const hc = $("#heroCanvas");
  heroCtx.clearRect(0,0,hc.width,hc.height);
  drawMotor(heroCtx, hc.width, hc.height, state.rotY, state.rotX, "#1a1a1a", phase, shake);

  const ic = $("#insetCanvas");
  insetCtx.clearRect(0,0,ic.width,ic.height);
  drawMotor(insetCtx, ic.width, ic.height, -state.rotY*0.8, 0.2, "#e8e8e6", phase, shake*0.6);

  const sc = $("#showcaseCanvas");
  showCtx.clearRect(0,0,sc.width,sc.height);
  const draw = state.form === "pressure" ? drawPump : state.form === "twin" ? drawTwin : drawMotor;
  draw(showCtx, sc.width, sc.height, state.rotY*0.85, state.rotX, "#e8e8e6", phase, shake*0.7);

  drawTrail(now);
  requestAnimationFrame(animate);
}
requestAnimationFrame(animate);

/* ---------------- reveal on scroll + counters ---------------- */
const io = new IntersectionObserver(entries => {
  for (const e of entries){
    if (!e.isIntersecting) continue;
    e.target.classList.add("in");
    $$("[data-count]", e.target.parentElement || document).forEach(el => {
      if (el.dataset.done) return; el.dataset.done = 1;
      const end = +el.dataset.count, t0 = performance.now();
      (function tick(now){
        const f = Math.min(1, (now-t0)/900);
        el.textContent = Math.round(end * f);
        if (f < 1) requestAnimationFrame(tick);
      })(t0);
    });
    io.unobserve(e.target);
  }
}, {threshold: 0.18});
$$(".reveal, .black-section").forEach(el => io.observe(el));

/* ---------------- showcase tabs ---------------- */
const FORMS = {
  rotating: ["ROTATING MACHINES", "Motors, spindles, gearboxes, conveyor drives — vibration and heat tell their story first.", "1 — 3", "33.3%"],
  pressure: ["PRESSURE SYSTEMS", "Pumps and compressors — pressure collapse, cavitation noise and vibration expose trouble early.", "2 — 3", "66.6%"],
  twin:     ["DIGITAL TWIN", "Every physical machine mirrored by a live sensor model — health, risk and remaining life, always current.", "3 — 3", "100%"],
};
$$(".show-tab").forEach(tab => tab.addEventListener("click", () => {
  $$(".show-tab").forEach(t => { t.classList.remove("is-active"); t.setAttribute("aria-selected","false"); });
  tab.classList.add("is-active"); tab.setAttribute("aria-selected","true");
  state.form = tab.dataset.form;
  const [label, desc, count, width] = FORMS[state.form];
  const labelEl = $("#showcaseLabel");
  labelEl.style.opacity = 0; labelEl.style.transform = "translateY(14px)";
  setTimeout(() => {
    labelEl.textContent = label;
    $("#showcaseDesc").textContent = desc;
    $("#showcaseCount").textContent = count;
    $("#showcaseProgress").style.width = width;
    labelEl.style.opacity = 1; labelEl.style.transform = "none";
  }, 220);
}));

/* ---------------- API helpers ---------------- */
async function api(path, options){
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}
const postJSON = (path, body) => api(path, {
  method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
});
const SEV_COLOR = {NORMAL:"#1d9e57", WATCH:"#d99a06", WARNING:"#e86a10", CRITICAL:"#ed1c24"};
const fmt = (v, d) => Number(v).toFixed(d);

/* ---------------- console rendering ---------------- */
function ringSVG(score, sev){
  const C = 2*Math.PI*22, off = C * (1 - score/100);
  return `<svg class="mc-ring" viewBox="0 0 54 54" aria-hidden="true">
    <circle class="ring-bg" cx="27" cy="27" r="22"/>
    <circle class="ring-fg" cx="27" cy="27" r="22" stroke="${SEV_COLOR[sev]}"
      stroke-dasharray="${C}" stroke-dashoffset="${off}"/></svg>`;
}
function renderMachines(){
  $("#machineGrid").innerHTML = state.machines.map(m => {
    const a = m.analysis;
    return `<button class="machine-card ${m.id===state.selectedId?"is-selected":""}"
      role="option" aria-selected="${m.id===state.selectedId}" data-id="${m.id}"
      aria-label="${m.name} ${m.id}, health ${a.health_score}, ${a.severity}">
      <span class="mc-id">${m.id} · ${m.type.toUpperCase()}</span>
      <h4>${m.name}</h4>
      <span class="mc-health">${ringSVG(a.health_score, a.severity)}
        <span class="mc-score">${a.health_score}<small>HEALTH</small></span></span>
      <span class="severity-chip sev-${a.severity} mc-chip">${a.severity}</span>
      <span class="mc-diag">${a.diagnosis_label}</span>
    </button>`;
  }).join("");
  $$(".machine-card").forEach(card => card.addEventListener("click", () => {
    state.selectedId = card.dataset.id;
    renderMachines(); renderDetail(); fetchDetail();
  }));
}
function renderStrip(report){
  $("#stripAvg").textContent = report.avg_health + " / 100";
  $("#stripRisk").textContent = report.machines_at_risk;
  $("#stripAlerts").textContent = report.active_alerts;
  $("#stripWorst").textContent = `${report.worst_machine.id} · ${report.worst_machine.health_score}`;
  $("#stripTime").textContent = new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"});
}
function renderDetail(){
  const m = selectedMachine();
  if (!m) return;
  const a = m.analysis;
  $("#detailType").textContent = `${m.id} · ${m.type.toUpperCase()} · FAULT: ${m.fault.replaceAll("_"," ").toUpperCase()}`;
  $("#detailName").textContent = `${m.name} ${m.id}`;
  const chip = $("#detailSeverity");
  chip.textContent = a.severity; chip.className = `severity-chip sev-${a.severity}`;
  $("#gaugeScore").textContent = a.health_score;
  const gauge = $("#gaugeFg");
  gauge.style.strokeDashoffset = 427 * (1 - a.health_score/100);
  gauge.style.stroke = SEV_COLOR[a.severity];
  $("#diagLabel").textContent = a.diagnosis_label;
  $("#confFill").style.width = (a.confidence*100) + "%";
  $("#confVal").textContent = Math.round(a.confidence*100) + "%";
  $("#riskVal").textContent = a.risk_pct + "%";
  $("#rulVal").textContent = a.rul_hours >= 720 ? "> 720 h" : a.rul_hours + " h";
  $("#zoneVal").textContent = a.vibration_zone.toUpperCase();
  $("#actionText").textContent = "→ " + a.recommended_action;
  $("#evidenceList").innerHTML = a.evidence.map(e => `<li>${e}</li>`).join("");
  $("#controlMachine").textContent = `${m.name} ${m.id}`;
  const tag = $("#heroLiveTag");
  tag.textContent = `${m.id} · VIBRATION ${fmt(m.readings.vibration_mm_s,2)} mm/s · HEALTH ${a.health_score}`;
  tag.classList.toggle("warn", a.severity === "WARNING" || a.severity === "CRITICAL");
  renderSensors(m);
  drawTrend();
}
function sparkline(canvas, values, color){
  const c = canvas.getContext("2d"), w = canvas.width, h = canvas.height;
  c.clearRect(0,0,w,h);
  if (values.length < 2) return;
  const min = Math.min(...values), max = Math.max(...values), span = (max-min) || 1;
  c.strokeStyle = color; c.lineWidth = 2.2; c.beginPath();
  values.forEach((v,i) => {
    const x = i/(values.length-1)*w, y = h-4 - (v-min)/span*(h-9);
    i ? c.lineTo(x,y) : c.moveTo(x,y);
  });
  c.stroke();
  c.lineTo(w,h); c.lineTo(0,h); c.closePath();
  c.fillStyle = color + "22"; c.fill();
}
function renderSensors(m){
  const history = (state.detail && state.detail.id === m.id) ? state.detail.history : [];
  $("#sensorGrid").innerHTML = SENSOR_ORDER.map(key => {
    const [label, unit, dec] = SENSOR_LABEL[key];
    const status = m.analysis.sensor_statuses[key];
    return `<div class="sensor-tile st-${status}">
      <span class="mono">${label}<span class="tile-dot"></span></span>
      <div class="tile-value">${fmt(m.readings[key], dec)} <small>${unit}</small></div>
      <div class="tile-base">Baseline ${fmt(m.baseline[key], dec)} ${unit} · ${status}</div>
      <canvas class="tile-spark" width="300" height="44" data-key="${key}"></canvas>
    </div>`;
  }).join("");
  $$(".tile-spark").forEach(cv => {
    const key = cv.dataset.key;
    sparkline(cv, history.map(p => p[key]), SEV_COLOR[m.analysis.sensor_statuses[key]]);
  });
}
function drawTrend(){
  const cv = $("#trendCanvas"), c = cv.getContext("2d");
  const history = state.detail ? state.detail.history : [];
  c.clearRect(0,0,cv.width,cv.height);
  c.strokeStyle = "#333330"; c.lineWidth = 1;
  for (let i=1;i<4;i++){ c.beginPath(); c.moveTo(0, cv.height*i/4); c.lineTo(cv.width, cv.height*i/4); c.stroke(); }
  if (history.length < 2){
    c.fillStyle = "#9a9a94"; c.font = "15px Consolas, monospace";
    c.fillText("Collecting live readings…", 24, 40); return;
  }
  const series = [
    ["vibration_mm_s", "#ed1c24", 0, 10, "mm/s"],
    ["bearing_temp_c", "#f59e0b", 30, 110, "°C"],
  ];
  for (const [key, color, lo, hi] of series){
    c.strokeStyle = color; c.lineWidth = 2.6; c.beginPath();
    history.forEach((p,i) => {
      const x = i/(history.length-1)*(cv.width-30)+10;
      const y = cv.height-16 - (Math.min(hi,Math.max(lo,p[key]))-lo)/(hi-lo)*(cv.height-40);
      i ? c.lineTo(x,y) : c.moveTo(x,y);
    });
    c.stroke();
    const last = history[history.length-1][key];
    c.fillStyle = color; c.font = "bold 15px Consolas, monospace";
    c.fillText(fmt(last, key==="vibration_mm_s"?2:1), cv.width-64,
      key==="vibration_mm_s" ? 28 : 52);
  }
  /* ISO danger line at 7.1 mm/s */
  const yDanger = cv.height-16 - (7.1/10)*(cv.height-40);
  c.save(); c.setLineDash([5,6]); c.strokeStyle = "rgba(237,28,36,.65)";
  c.beginPath(); c.moveTo(0,yDanger); c.lineTo(cv.width,yDanger); c.stroke(); c.restore();
  c.fillStyle = "#ed1c24"; c.font = "11px Consolas, monospace";
  c.fillText("ISO DANGER 7.1 mm/s", 14, yDanger-7);
}
function renderAlerts(){
  const box = $("#alertsList");
  if (!state.alerts.length){
    box.innerHTML = `<p class="alerts-empty">No alerts yet. Inject a fault and wait for WARNING.</p>`;
    return;
  }
  box.innerHTML = state.alerts.slice(0, 8).map(a => `
    <div class="alert-item ${a.severity==="CRITICAL"?"crit":""} ${a.acknowledged?"acked":""}">
      <div class="alert-head"><b>${a.machine_name}</b>
        <span class="severity-chip sev-${a.severity}">${a.severity}</span></div>
      <p>${a.message}</p>
      <span class="alert-time mono">${new Date(a.created_at).toLocaleTimeString()} · HEALTH ${a.health_score}/100</span>
      ${a.acknowledged ? `<span class="alert-time mono">✓ ACKNOWLEDGED</span>`
        : `<button class="ack-btn" data-ack="${a.id}">ACKNOWLEDGE</button>`}
    </div>`).join("");
  $$("[data-ack]").forEach(btn => btn.addEventListener("click", async () => {
    try { await postJSON(`/api/alerts/${btn.dataset.ack}/ack`, {}); poll(); }
    catch (e){ $("#controlStatus").textContent = e.message; }
  }));
}

/* ---------------- fault controls ---------------- */
$$("#faultGrid [data-fault]").forEach(btn => btn.addEventListener("click", async () => {
  const status = $("#controlStatus");
  try {
    const r = await postJSON("/api/scenario", {machine_id: state.selectedId, fault: btn.dataset.fault});
    status.textContent = "▶ " + r.message + " Watch health, evidence and alerts.";
    poll();
  } catch (e){ status.textContent = "✕ " + e.message; }
}));
$("#maintenanceBtn").addEventListener("click", async () => {
  const status = $("#controlStatus");
  try {
    const r = await postJSON("/api/maintenance", {machine_id: state.selectedId});
    status.textContent = "✓ " + r.message;
    poll();
  } catch (e){ status.textContent = "✕ " + e.message; }
});

/* ---------------- manual analyzer ---------------- */
const PRESETS = {
  healthy:  {vibration_mm_s:1.6,bearing_temp_c:58,motor_current_a:42,pressure_bar:2.1,rpm:1480,acoustic_db:68,oil_quality_pct:92,load_pct:64},
  bearing:  {vibration_mm_s:5.4,bearing_temp_c:84,motor_current_a:48,pressure_bar:2.0,rpm:1465,acoustic_db:86,oil_quality_pct:66,load_pct:70},
  critical: {vibration_mm_s:9.2,bearing_temp_c:97,motor_current_a:56,pressure_bar:1.7,rpm:1410,acoustic_db:94,oil_quality_pct:42,load_pct:88},
};
$("#inputGrid").innerHTML = SENSOR_ORDER.map(key => {
  const [label, unit] = SENSOR_LABEL[key];
  return `<div class="input-field">
    <label for="in-${key}">${label} (${unit})</label>
    <input id="in-${key}" name="${key}" type="number" step="any" required value="${PRESETS.healthy[key]}">
  </div>`;
}).join("");
$$(".preset-btn").forEach(btn => btn.addEventListener("click", () => {
  const preset = PRESETS[btn.dataset.preset];
  SENSOR_ORDER.forEach(k => { $("#in-"+k).value = preset[k]; });
  $("#analyzerForm").requestSubmit();
}));
$("#analyzerForm").addEventListener("submit", async e => {
  e.preventDefault();
  const status = $("#analyzerStatus");
  const body = {};
  for (const k of SENSOR_ORDER) body[k] = Number($("#in-"+k).value);
  try {
    const r = await postJSON("/api/analyze", body);
    status.textContent = "";
    $("#resHealth").textContent = r.health_score;
    $("#resHealth").style.color = SEV_COLOR[r.severity];
    const chip = $("#resSeverity");
    chip.textContent = r.severity; chip.className = `severity-chip sev-${r.severity}`;
    $("#resDiag").textContent = r.diagnosis_label;
    $("#resMeta").innerHTML =
      `CONFIDENCE ${Math.round(r.confidence*100)}% · FAILURE RISK ${r.risk_pct}%<br>` +
      `EST. LIFE LEFT ${r.rul_hours >= 720 ? "> 720" : r.rul_hours} H · VIBRATION ZONE ${r.vibration_zone.toUpperCase()}`;
    $("#resEvidence").innerHTML = r.evidence.map(x => `<li>${x}</li>`).join("");
    $("#resAction").textContent = "→ " + r.recommended_action;
  } catch (err){
    status.textContent = "✕ " + err.message;
  }
});

/* ---------------- polling ---------------- */
async function fetchDetail(){
  try { state.detail = await api(`/api/machines/${state.selectedId}`); }
  catch { /* banner handled by poll */ }
}
async function poll(){
  try {
    const [machines, report, alerts] = await Promise.all([
      api("/api/machines"), api("/api/report"), api("/api/alerts"),
    ]);
    state.machines = machines.machines;
    state.alerts = alerts.alerts;
    if (!state.machines.some(m => m.id === state.selectedId))
      state.selectedId = state.machines[0].id;
    await fetchDetail();
    renderMachines(); renderStrip(report); renderDetail(); renderAlerts();
    if (!state.backendOk){ state.backendOk = true; $("#backendBanner").hidden = true; }
  } catch {
    state.backendOk = false;
    $("#backendBanner").hidden = false;
  }
}
poll();
setInterval(poll, 2000);
