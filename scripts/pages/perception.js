import { banner } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
let observations = [];
let inspecting = null;

function drawBoxes(boxes) {
  document.querySelectorAll("#cam .bbox").forEach(b => b.remove());
  const img = $("camImg");
  if (!img.naturalWidth) return;
  // Boxes are normalised to the image; map them onto the letter-boxed <img>.
  const box = $("cam").getBoundingClientRect();
  const scale = Math.min(box.width / img.naturalWidth, box.height / img.naturalHeight);
  const w = img.naturalWidth * scale, h = img.naturalHeight * scale, ox = (box.width - w) / 2, oy = (box.height - h) / 2;
  for (const b of boxes || []) {
    const [x, y, bw, bh] = b.bbox || [];
    if ([x, y, bw, bh].some(v => typeof v !== "number")) continue;
    const el = document.createElement("div");
    el.className = "bbox";
    Object.assign(el.style, { left: `${ox + x * w}px`, top: `${oy + y * h}px`, width: `${bw * w}px`, height: `${bh * h}px` });
    el.innerHTML = `<span>${A.esc(b.label)} ${b.confidence != null ? A.num(b.confidence * 100, 0) + "%" : ""}</span>`;
    $("cam").appendChild(el);
  }
}

async function refreshFrame() {
  try {
    const r = await A.api("/api/camera/latest");
    const f = r.frame;
    $("camSource").innerHTML = f ? A.sourceTag(r.source) : "";
    if (!f) {
      $("camImg").style.display = "none";
      $("camEmpty").hidden = false;
      $("camEmpty").textContent = A.status?.link.connected ? "Vehicle connected - no camera frames yet." : "No vehicle connected.";
      return;
    }
    $("camEmpty").hidden = true;
    $("camImg").style.display = "block";
    $("camImg").onload = () => drawBoxes(f.boxes);
    $("camImg").src = `data:image/jpeg;base64,${f.jpeg}`;
    $("camAge").textContent = `frame ${A.time(f.received_at)}`;
    $("pBoxes").textContent = (f.boxes || []).length;
  } catch { /* status bar shows backend state */ }
}

function showObservation(o) {
  if (!o) return;
  $("pTime").textContent = A.time(o.received_at);
  $("pId").textContent = o.id;
  $("pLat").textContent = o.latency_ms != null ? `${o.latency_ms} ms` : "--";
  $("pModel").textContent = o.model || "--";
  $("pConf").textContent = o.confidence != null ? `${A.num(o.confidence * 100, 0)}%` : "--";
  $("pConfBar").style.width = `${(o.confidence || 0) * 100}%`;
  $("pSummary").textContent = o.summary || "(no summary)";
  $("pJson").textContent = JSON.stringify(o.structured, null, 2);
}

function renderHistory() {
  $("hist").innerHTML = observations.length ? observations.slice(0, 200).map(o => `
    <tr class="${inspecting?.id === o.id ? "selected" : ""}" data-id="${A.esc(o.id)}" style="cursor:pointer" tabindex="0">
      <td class="mono">${A.time(o.received_at)}</td><td class="mono">${A.esc(o.id)}</td>
      <td>${A.esc((o.summary || JSON.stringify(o.structured)).slice(0, 120))}</td>
      <td class="small">${A.esc(o.model || "")}</td><td class="mono">${o.latency_ms ?? "--"} ms</td></tr>`).join("")
    : '<tr><td colspan="5" class="empty">No observations yet.</td></tr>';
}

async function refreshObs() {
  try {
    observations = (await A.api("/api/perception/observations?limit=200")).observations;
    if (!inspecting) showObservation(observations[0]);
    renderHistory();
  } catch { /* ignore */ }
}

$("hist").addEventListener("click", e => {
  const tr = e.target.closest("tr[data-id]");
  if (!tr) return;
  inspecting = inspecting?.id === tr.dataset.id ? null : observations.find(o => o.id === tr.dataset.id);
  showObservation(inspecting || observations[0]);
  renderHistory();
});
$("hist").addEventListener("keydown", e => { if (e.key === "Enter") e.target.closest("tr[data-id]")?.click(); });

A.on("camera_frame", refreshFrame);
A.on("observation", refreshObs);
A.onStatus(s => banner($("linkBanner"), s));
new ResizeObserver(() => refreshFrame()).observe($("cam"));
refreshFrame();
refreshObs();
setInterval(refreshFrame, 2000);
setInterval(refreshObs, 4000);
