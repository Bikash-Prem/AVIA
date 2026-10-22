import { banner } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
const map = new window.AERISMap2D($("map"));
let selected = null;

document.querySelectorAll("[data-layer]").forEach(cb => cb.addEventListener("change", () => map.toggle(cb.dataset.layer, cb.checked)));
$("mExport").onclick = () => { location.href = `${A.origin}/api/map/export`; };
$("dets").addEventListener("click", e => {
  const it = e.target.closest("[data-id]");
  if (!it) return;
  selected = selected === it.dataset.id ? null : it.dataset.id;
  refresh();
});

function gridStats(g) {
  const raw = atob(g.data);
  let known = 0, occ = 0;
  for (let i = 0; i < raw.length; i++) {
    const v = raw.charCodeAt(i) << 24 >> 24;
    if (v >= 0) known++;
    if (v >= 50) occ++;
  }
  return { known, occ };
}

async function refresh() {
  try {
    const d = await A.api("/api/map/current");
    map.set(d, { selected });
    $("mEmpty").hidden = Boolean(d.map || d.telemetry);
    $("mEmpty").textContent = d.connected ? "Vehicle connected - waiting for map data…" : "No vehicle connected.";
    $("mSource").innerHTML = d.connected ? A.sourceTag(d.source) : "";
    $("mOverlay").innerHTML = d.connected ? A.sourceTag(d.source) : "";
    const g = d.map?.grid;
    if (g) {
      const st = gridStats(g), cell = g.resolution_m ** 2;
      $("cAge").textContent = A.time(d.map.received_at);
      $("cGrid").textContent = `${g.width}×${g.height} @ ${g.resolution_m} m`;
      $("cKnown").textContent = `${A.num(st.known * cell, 1)} m²`;
      $("cOcc").textContent = st.occ;
      $("cFront").textContent = (d.map.frontiers || []).length;
    }
    let len = 0;
    for (let i = 1; i < d.trail.length; i++) len += Math.hypot(d.trail[i][0] - d.trail[i - 1][0], d.trail[i][1] - d.trail[i - 1][1]);
    $("cTraj").textContent = `${A.num(len, 1)} m`;
    $("cDet").textContent = d.detections.filter(x => x.position?.x != null).length;
    $("cSigma").textContent = d.telemetry?.localization ? `${A.num(d.telemetry.localization.sigma_m, 2)} m` : "--";
    $("dets").innerHTML = d.detections.length ? d.detections.map(x => `
      <div class="item clickable row ${selected === x.id ? "active" : ""}" data-id="${A.esc(x.id)}" tabindex="0">
        <span class="dot ${x.verification === "verified" ? "s-ok" : x.verification === "rejected" ? "s-off" : "s-bad"}"></span>
        <b>${A.esc(x.target)}</b><span class="mono dim small">${A.esc(x.id)}</span><span class="spacer"></span>
        <span class="small">${A.num(x.confidence * 100, 0)}%</span></div>`).join("") : '<div class="dim small">None yet.</div>';
  } catch (e) {
    $("mEmpty").hidden = false;
    $("mEmpty").textContent = e.message;
  }
}
A.onStatus(s => banner($("linkBanner"), s));
refresh();
setInterval(refresh, 1000);
