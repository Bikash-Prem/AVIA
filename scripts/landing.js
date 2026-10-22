/* AERIS landing: one Three.js stage behind the hero and the pinned mission story, driven by GSAP ScrollTrigger. */
import * as THREE from "../vendor/three/three.module.min.js";
import { buildDrone } from "./aeris-drone3d.js";

const gsap = window.gsap;
gsap.registerPlugin(window.ScrollTrigger);
const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const small = window.matchMedia("(max-width: 900px)").matches;
const $ = (id) => document.getElementById(id);

// ------------------------------------------------------------------ HUD clock + marquee
const tickClock = () => { $("utc").textContent = `${new Date().toISOString().slice(11, 19)} UTC`; };
tickClock(); setInterval(tickClock, 1000);
const COMMANDS = [
  "search the classroom for students and count them",
  "find every tree within 40 m of the takeoff point",
  "check the corridor for a red backpack and take a photo",
  "look for open doorways on this floor",
  "count the chairs in the lab and come back",
  "inspect the parked cars in the yard",
];
$("marquee").innerHTML = [...COMMANDS, ...COMMANDS].map(c => `<span><span class="text-cyan">›</span> ${c}</span>`).join("");

// header gains a glass backing once the page scrolls, so content never runs under the nav text
const nav = $("topnav");
const navState = () => {
  const on = window.scrollY > 40;
  nav.style.background = on ? "rgba(6,10,18,.82)" : "transparent";
  nav.style.backdropFilter = on ? "blur(14px)" : "none";
  nav.style.borderColor = on ? "rgba(0,213,255,.14)" : "transparent";
};
window.addEventListener("scroll", navState, { passive: true });
navState();

// ------------------------------------------------------------------ scene
const canvas = $("stage");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: !small, alpha: false, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.25 : 1.75));
renderer.setClearColor(0x060a12);
const scene = new THREE.Scene();
scene.fog = new THREE.FogExp2(0x060a12, 0.045);
const camera = new THREE.PerspectiveCamera(small ? 55 : 42, 1, 0.1, 200);

let seed = 11;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

// classroom point cloud: floor, walls, board, desks, and seated students (targets)
const pts = [];
const add = (x, y, z, t = 0) => pts.push([x, y, z, t]);
const rect = (x0, y0, z0, x1, y1, z1, n, t = 0) => { for (let i = 0; i < n; i++) add(x0 + rnd() * (x1 - x0), y0 + rnd() * (y1 - y0), z0 + rnd() * (z1 - z0), t); };
rect(-6, 0, -4.5, 6, 0, 4.5, small ? 2600 : 4200);
rect(-6, 0, -4.5, 6, 3, -4.5, 1700); rect(-6, 0, 4.5, 6, 3, 4.5, 1300);
rect(-6, 0, -4.5, -6, 3, 4.5, 1200); rect(6, 0, -4.5, 6, 3, 4.5, 1200);
rect(-5.9, 1.0, -4.45, -1.6, 2.2, -4.45, 900);
for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) {
  const x = -4.2 + c * 2.7, z = -2 + r * 2.2;
  rect(x - 0.55, 0.75, z - 0.35, x + 0.55, 0.78, z + 0.35, 110);
  rect(x - 0.55, 0, z - 0.35, x - 0.5, 0.75, z - 0.3, 16); rect(x + 0.5, 0, z + 0.3, x + 0.55, 0.75, z + 0.35, 16);
}
const STUDENTS = [[-4.2, -2], [-1.5, -2], [1.2, -0.2], [3.9, 2.2], [-1.5, 2.2], [3.9, -2]];
for (const [x, z] of STUDENTS) for (let i = 0; i < 190; i++) {
  const a = rnd() * Math.PI * 2, h = rnd();
  if (h < 0.78) add(x + Math.cos(a) * 0.2, 0.55 + h * 0.8, z + 0.5 + Math.sin(a) * 0.16, 1);
  else { const b = rnd() * Math.PI * 2, c = rnd() * Math.PI; add(x + Math.sin(c) * Math.cos(b) * 0.12, 1.45 + Math.cos(c) * 0.12, z + 0.5 + Math.sin(c) * Math.sin(b) * 0.12, 1); }
}

const PATH = [[-5, 1.5, 3.7], [-5, 1.6, 0.4], [-2.6, 1.7, -3.4], [2.2, 1.7, -3.6], [4.6, 1.6, -0.6], [2.8, 1.6, 3.2], [-1.6, 1.6, 3.0], [-5, 1.5, 3.7]];
const curve = new THREE.CatmullRomCurve3(PATH.map(p => new THREE.Vector3(...p)), false, "catmullrom", 0.4);
const samples = curve.getSpacedPoints(240);

const n = pts.length;
const pos = new Float32Array(n * 3), aT = new Float32Array(n), aTarget = new Float32Array(n), aRnd = new Float32Array(n);
pts.forEach(([x, y, z, t], i) => {
  pos.set([x, y, z], i * 3);
  let best = 1e9, bi = 0;
  for (let s = 0; s < samples.length; s += 2) {
    const d = (samples[s].x - x) ** 2 + (samples[s].y - y) ** 2 * 0.3 + (samples[s].z - z) ** 2;
    if (d < best) { best = d; bi = s; }
  }
  aT[i] = Math.max(0, bi / samples.length - 0.06) + best * 0.0004;
  aTarget[i] = t; aRnd[i] = rnd();
});
const geo = new THREE.BufferGeometry();
geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
geo.setAttribute("aT", new THREE.BufferAttribute(aT, 1));
geo.setAttribute("aTarget", new THREE.BufferAttribute(aTarget, 1));
geo.setAttribute("aRnd", new THREE.BufferAttribute(aRnd, 1));
const U = { uScan: { value: 0 }, uFind: { value: 0 }, uTime: { value: 0 }, uPx: { value: 1 }, uGhost: { value: 0.12 } };
const cloud = new THREE.Points(geo, new THREE.ShaderMaterial({
  uniforms: U, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  vertexShader: `
    attribute float aT; attribute float aTarget; attribute float aRnd;
    uniform float uScan, uFind, uTime, uPx, uGhost;
    varying vec3 vC; varying float vA;
    void main() {
      float r = clamp((uScan - aT) * 28.0, 0.0, 1.0);
      float edge = smoothstep(0.06, 0.0, abs(uScan - aT)) * step(0.001, uScan) * step(uScan, 0.999);
      vec3 base = mix(vec3(0.0, 0.55, 0.75), vec3(0.75, 0.95, 1.0), clamp(position.y / 3.0, 0.0, 1.0));
      vec3 c = mix(base, vec3(1.0, 0.69, 0.13), aTarget * uFind);
      c = mix(c, vec3(1.0), edge * 0.8);
      vC = c;
      float twinkle = 0.75 + 0.25 * sin(uTime * 2.0 + aRnd * 30.0);
      vA = (uGhost + r * (0.9 - uGhost) + edge) * twinkle + aTarget * uFind * 0.6;
      vec4 mv = modelViewMatrix * vec4(position, 1.0);
      gl_PointSize = uPx * (2.2 + r * 1.6 + edge * 2.5 + aTarget * uFind * 2.0) * (12.0 / -mv.z);
      gl_Position = projectionMatrix * mv;
    }`,
  fragmentShader: `
    varying vec3 vC; varying float vA;
    void main() {
      float d = length(gl_PointCoord - 0.5);
      if (d > 0.5) discard;
      gl_FragColor = vec4(vC, vA * smoothstep(0.5, 0.0, d));
    }`,
}));
cloud.frustumCulled = false;
scene.add(cloud);

// planned path (dashed) and flown path
const linePts = curve.getPoints(320);
const planLine = new THREE.Line(new THREE.BufferGeometry().setFromPoints(linePts),
  new THREE.LineDashedMaterial({ color: 0x2ef29a, dashSize: 0.3, gapSize: 0.22, transparent: true, opacity: 0 }));
planLine.computeLineDistances();
planLine.geometry.setDrawRange(0, 0);
scene.add(planLine);
const flown = new THREE.Line(new THREE.BufferGeometry().setFromPoints(linePts), new THREE.LineBasicMaterial({ color: 0x00d5ff, transparent: true, opacity: 0.95 }));
flown.geometry.setDrawRange(0, 0);
scene.add(flown);

// floor grid
const grid = new THREE.GridHelper(40, 80, 0x0b3a4a, 0x08222d);
grid.position.y = -0.01;
grid.material.transparent = true; grid.material.opacity = 0.55;
scene.add(grid);

// drone + scan ring under it
const drone = buildDrone();
drone.scale.setScalar(2.4);
scene.add(drone);
const scanRing = new THREE.Mesh(new THREE.RingGeometry(0.9, 0.95, 64), new THREE.MeshBasicMaterial({ color: 0x00d5ff, transparent: true, opacity: 0, side: THREE.DoubleSide, blending: THREE.AdditiveBlending }));
scanRing.rotation.x = -Math.PI / 2;
scene.add(scanRing);

// target reticles: ring on the floor + beam
const reticles = STUDENTS.map(([x, z]) => {
  const g = new THREE.Group();
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.48, 4, 1), new THREE.MeshBasicMaterial({ color: 0xffb020, transparent: true, opacity: 0, side: THREE.DoubleSide }));
  ring.rotation.x = -Math.PI / 2;
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 3, 6), new THREE.MeshBasicMaterial({ color: 0xffb020, transparent: true, opacity: 0 }));
  beam.position.y = 1.5;
  g.add(ring, beam);
  g.position.set(x, 0.02, z + 0.5);
  scene.add(g);
  return { g, ring, beam };
});

// ------------------------------------------------------------------ state + render loop
const S = { fly: 0, plan: 0, find: 0, mx: 0, my: 0, cam: 0 };
// camera keyframes: hero close-up -> wide plan view -> following -> overview
const CAM = small ? [
  { p: [-8.5, 3.4, 8.8], t: [-5, 0.4, 3.7] },
  { p: [0, 18, 14], t: [0, 0, 1.5] },
  { p: [-11, 9, 11], t: [0, 0.5, 1.5] },
  { p: [9, 13, 10], t: [0, 0.3, 1.5] },
] : [
  { p: [-8.6, 3.3, 11.2], t: [-7.3, 1.35, 3.0] },
  { p: [1, 15, 13], t: [-3.2, 0, 0] },
  { p: [-9, 7.5, 11], t: [-3.4, 0.8, 0.6] },
  { p: [11, 12.5, 10], t: [-4.6, 0.4, 2.4] },
];
const vP = new THREE.Vector3(), vT = new THREE.Vector3(), tmp = new THREE.Vector3(), tan = new THREE.Vector3();
function camAt(k) {
  const i = Math.min(Math.floor(k), CAM.length - 2), f = k - i;
  const e = f * f * (3 - 2 * f);
  vP.fromArray(CAM[i].p).lerp(tmp.fromArray(CAM[i + 1].p), e);
  vT.fromArray(CAM[i].t).lerp(tmp.fromArray(CAM[i + 1].t), e);
}

function resize() {
  const w = window.innerWidth, h = window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  U.uPx.value = renderer.getPixelRatio();
}
window.addEventListener("resize", resize);
resize();

let running = true;
const clock = new THREE.Clock();
function frame() {
  requestAnimationFrame(frame);
  if (!running || document.hidden) return;
  const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;
  U.uTime.value = t;
  U.uScan.value = S.fly;
  U.uFind.value = S.find;

  // drone along the path (hovering at the start before the flight)
  const f = Math.min(Math.max(S.fly, 0), 0.9999);
  curve.getPointAt(f, tmp);
  drone.position.copy(tmp);
  drone.position.y += calm ? 0 : Math.sin(t * 1.7) * 0.05;
  drone.position.y -= S.find * (drone.position.y - 0.12);  // final step: land at the takeoff point
  curve.getTangentAt(f, tan);
  const yaw = Math.atan2(tan.x, tan.z) + Math.PI;
  drone.rotation.y = S.fly > 0.001 ? yaw : yaw + (calm ? 0 : Math.sin(t * 0.4) * 0.35);
  drone.rotation.z = calm ? 0 : Math.sin(t * 1.3) * 0.04;
  for (const r of drone.userData.rotors) r.rotation.y += dt * 40;
  flown.geometry.setDrawRange(0, Math.floor(320 * S.fly));
  planLine.geometry.setDrawRange(0, Math.floor(320 * S.plan));
  planLine.material.opacity = Math.min(1, S.plan * 3) * 0.75;

  scanRing.position.set(drone.position.x, 0.02, drone.position.z);
  const pulse = (t * 0.8) % 1;
  scanRing.scale.setScalar(0.4 + pulse * 3.2);
  scanRing.material.opacity = S.fly > 0.001 && S.fly < 0.999 ? (1 - pulse) * 0.7 : 0;

  // reticles appear once the scan passed them and the "find" phase lights them
  reticles.forEach(({ g, ring, beam }, i) => {
    const seen = Math.min(1, S.find * 1.6 - i * 0.08);
    ring.material.opacity = Math.max(0, seen);
    beam.material.opacity = Math.max(0, seen) * 0.55;
    ring.rotation.z = t * 0.8 + i;
    g.scale.setScalar(1 + (1 - Math.max(0, Math.min(1, seen))) * 0.8);
  });

  // camera: scroll keyframe + mouse parallax
  camAt(S.cam);
  if (!calm) { vP.x += S.mx * 1.2; vP.y += S.my * 0.8; }
  camera.position.lerp(vP, 0.08);
  camera.lookAt(vT);
  renderer.render(scene, camera);
  if (S.cam > 0.5) {  // story HUD counters follow the rendered state, not the scroll event
    $("kMapped").textContent = `${Math.round(S.fly * 100)}%`;
    $("kStep").textContent = S.fly >= 0.98 ? "4 / 5" : S.fly > 0 ? "2 / 5" : "1 / 5";
    $("kFound").textContent = String(Math.round(S.find * STUDENTS.length));
  }
}
camAt(0);
camera.position.copy(vP);
frame();

if (!calm) {
  window.addEventListener("pointermove", e => {
    S.mx = (e.clientX / window.innerWidth - 0.5) * 2;
    S.my = (e.clientY / window.innerHeight - 0.5) * -2;
  }, { passive: true });
}

// ------------------------------------------------------------------ hero boot sequence (the one orchestrated moment)
const title = $("heroTitle");
const FINAL = title.textContent;
const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#/<>_";
function scramble(el, text, dur) {
  const o = { p: 0 };
  return gsap.to(o, {
    p: 1, duration: dur, ease: "power2.out",
    onUpdate() {
      const k = Math.floor(o.p * text.length);
      el.textContent = text.split("").map((ch, i) => (i < k || ch === " " ? ch : GLYPHS[Math.floor(Math.random() * GLYPHS.length)])).join("");
    },
    onComplete() { el.textContent = text; },
  });
}
if (!calm) {
  gsap.set(["#heroLead", "#heroCta", "#heroStats", "#scrollHint"], { opacity: 0, y: 16 });
  gsap.set("#boot", { opacity: 0 });
  gsap.set(canvas, { opacity: 0 });
  gsap.timeline({ delay: 0.15 })
    .to(canvas, { opacity: 1, duration: 1.4, ease: "power2.out" })
    .to("#boot", { opacity: 1, duration: 0.2 }, 0.2)
    .add(scramble($("boot"), $("boot").textContent, 0.8), 0.2)
    .add(scramble(title, FINAL, 1.3), 0.45)
    .to(["#heroLead", "#heroCta", "#heroStats"], { opacity: 1, y: 0, duration: 0.8, stagger: 0.1, ease: "power3.out" }, 1.2)
    .to("#scrollHint", { opacity: 1, y: 0, duration: 0.6 }, 1.8);
}

// magnetic primary buttons (two focal elements only)
if (!calm && !small) {
  document.querySelectorAll(".magnet").forEach(el => {
    const xTo = gsap.quickTo(el, "x", { duration: 0.5, ease: "elastic.out(1, 0.45)" });
    const yTo = gsap.quickTo(el, "y", { duration: 0.5, ease: "elastic.out(1, 0.45)" });
    el.addEventListener("pointermove", e => {
      const r = el.getBoundingClientRect();
      xTo((e.clientX - r.left - r.width / 2) * 0.25);
      yTo((e.clientY - r.top - r.height / 2) * 0.35);
    });
    el.addEventListener("pointerleave", () => { xTo(0); yTo(0); });
  });
}

// ------------------------------------------------------------------ pinned mission story
const chapters = [...document.querySelectorAll(".chapter")];
const command = "Go into the classroom, search for students, count them and come back.";
const typed = $("typed");
let current = -1;
function showChapter(i) {
  if (i === current) return;
  current = i;
  $("chapterNo").textContent = String(i + 1).padStart(2, "0");
  chapters.forEach((el, k) => {
    if (k === i) gsap.fromTo(el, { autoAlpha: 0, y: 24 }, { autoAlpha: 1, y: 0, duration: calm ? 0 : 0.55, ease: "power3.out", overwrite: true });
    else gsap.to(el, { autoAlpha: 0, y: k < i ? -24 : 24, duration: calm ? 0 : 0.3, overwrite: true });
  });
  if (i === 1 && !calm) gsap.fromTo("#planList li", { opacity: 0, x: -10 }, { opacity: 1, x: 0, stagger: 0.08, duration: 0.35 });
}

if (calm) {
  // Reduced motion: no pinning; show the finished mission state and all chapters stacked.
  S.fly = 1; S.plan = 1; S.find = 1; S.cam = 3;
  typed.textContent = command;
  $("story").style.height = "auto";
  $("story").firstElementChild.style.position = "relative";
  chapters.forEach(el => { el.style.position = "relative"; el.style.top = "0"; el.style.marginTop = "48px"; gsap.set(el, { autoAlpha: 1 }); });
  $("kMapped").textContent = "100%"; $("kFound").textContent = String(STUDENTS.length); $("kStep").textContent = "5 / 5";
} else {
  showChapter(0);
  const story = gsap.timeline({
    defaults: { ease: "none" },
    scrollTrigger: {
      trigger: "#story", start: "top top", end: () => `+=${window.innerHeight * 4}`, pin: true, scrub: 0.8, anticipatePin: 1,
      onUpdate(self) {
        const p = self.progress;
        $("chapterBar").style.transform = `scaleX(${p})`;
        showChapter(p < 0.22 ? 0 : p < 0.42 ? 1 : p < 0.78 ? 2 : 3);
        typed.textContent = command.slice(0, Math.round(Math.min(1, p / 0.18) * command.length));
      },
    },
  });
  story
    .to(S, { cam: 1, duration: 0.22 }, 0)
    .to(S, { plan: 1, duration: 0.18 }, 0.22)
    .to(S, { cam: 2, duration: 0.12 }, 0.4)
    .to(S, { fly: 1, duration: 0.36 }, 0.42)
    .to(S, { cam: 3, duration: 0.16 }, 0.78)
    .to(S, { find: 1, duration: 0.18 }, 0.8)
    .to({}, { duration: 0.04 });

  // fade the hero copy away as the story takes over, and stop rendering once past it
  gsap.to("#hero > div", { opacity: 0, y: -40, ease: "none", scrollTrigger: { trigger: "#hero", start: "top top", end: "bottom 30%", scrub: true } });
  window.ScrollTrigger.create({
    trigger: "#skills", start: "top bottom", end: "bottom top",
    onEnter: () => { running = false; }, onLeaveBack: () => { running = true; },
  });
}
