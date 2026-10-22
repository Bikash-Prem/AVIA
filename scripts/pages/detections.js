import { banner } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
const VERIFY = { unverified: ["Unverified", "warn"], verified: ["Operator-verified", "live"], rejected: ["Rejected (false positive)", "muted"] };
let items = [];
let filter = "";
let selected = null;
let detailMap = null;
let mapData = null;
let lastSig = "";

function thumb(d) {
  if (d.thumbnail_jpeg) return `<img src="data:image/jpeg;base64,${d.thumbnail_jpeg}" alt="${A.esc(d.target)} detection crop" style="width:96px;height:64px;object-fit:cover;border-radius:6px;border:1px solid var(--line);flex:none">`;
  return `<div style="width:96px;height:64px;border-radius:6px;border:1px dashed var(--line-2);display:grid;place-items:center;flex:none" class="small dim">no image</div>`;
}

function renderList() {
  const shown = items.filter(d => !filter || d.target === filter);
  $("dCount").textContent = `${shown.length} shown · ${items.length} total`;
  $("dlist").innerHTML = shown.length ? shown.map(d => {
    const [label, cls] = VERIFY[d.verification] || VERIFY.unverified;
    return `<div class="item clickable row ${selected === d.id ? "active" : ""}" data-id="${A.esc(d.id)}" tabindex="0" style="gap:12px;align-items:flex-start">
      ${thumb(d)}
      <div style="flex:1;min-width:0">
        <div class="row"><b>${A.esc(d.target)}</b><span class="mono dim small">${A.esc(d.id)}</span><span class="spacer"></span><span class="tag ${cls}">${label}</span></div>
        <div class="small muted">${d.position?.x != null ? `(${A.num(d.position.x, 1)}, ${A.num(d.position.y, 1)}) m` : "position unknown"} · first seen ${A.time(d.first_seen)}</div>
        <div class="small">Confidence ${A.num(d.confidence * 100, 0)}% · ${A.esc(A.human(d.state))}${d.label && d.label !== d.target ? ` · label “${A.esc(d.label)}”` : ""}</div>
      </div></div>`;
  }).join("") : A.empty(items.length ? "No detections for this target." : "No detections yet. They appear here when the vehicle reports them during a mission.");
}

function renderTargets(targets) {
  $("targets").innerHTML = [`<button data-t="" aria-pressed="${!filter}">All</button>`,
    ...targets.map(t => `<button data-t="${A.esc(t)}" aria-pressed="${filter === t}">${A.esc(t)}</button>`)].join("");
}

function renderDetail() {
  const d = items.find(x => x.id === selected);
  if (!d) return;
  const [label, cls] = VERIFY[d.verification] || VERIFY.unverified;
  $("detail").innerHTML = `
    <div class="card-head"><h2><i data-lucide="crosshair"></i>${A.esc(d.target)} · <span class="mono">${A.esc(d.id)}</span></h2><span class="tag ${cls}">${label}</span>${A.sourceTag(d.source)}</div>
    <div class="grid g-2" style="gap:12px">
      <div class="viewer" style="height:300px;min-height:300px"><canvas id="dmap"></canvas></div>
      <div class="list">
        ${d.thumbnail_jpeg ? `<img src="data:image/jpeg;base64,${d.thumbnail_jpeg}" alt="Detection image" style="width:100%;max-height:200px;object-fit:contain;border-radius:8px;border:1px solid var(--line)">` : ""}
        <dl class="kv">
          <dt>Position (map)</dt><dd class="mono">${d.position?.x != null ? `x ${A.num(d.position.x, 2)} · y ${A.num(d.position.y, 2)} · z ${A.num(d.position.z, 2)}` : "unknown"}</dd>
          <dt>Uncertainty</dt><dd>${d.position_sigma_m != null ? `σ ${A.num(d.position_sigma_m, 2)} m` : "not reported"}</dd>
          <dt>Confidence</dt><dd>${A.num(d.confidence * 100, 0)}%</dd>
          <dt>State</dt><dd>${A.esc(A.human(d.state))}</dd>
          <dt>Seen</dt><dd>${A.time(d.first_seen)} → ${A.time(d.last_seen)} (${d.track.length} updates)</dd>
        </dl>
        <div class="btn-row">
          <button class="btn good" data-v="verified"><i data-lucide="badge-check"></i>Mark verified</button>
          <button class="btn" data-v="rejected"><i data-lucide="ban"></i>Reject</button>
          <button class="btn ghost" data-v="unverified"><i data-lucide="rotate-ccw"></i>Reset</button>
        </div>
      </div>
    </div>
    <h3>Track history</h3>
    <div class="table-wrap" style="max-height:260px;overflow:auto"><table><thead><tr><th>Time</th><th>Position</th><th>Confidence</th></tr></thead><tbody>
      ${d.track.slice().reverse().map(t => `<tr><td class="mono">${A.time(t.at)}</td><td class="mono">${t.x != null ? `${A.num(t.x, 2)}, ${A.num(t.y, 2)}` : "-"}</td><td>${A.num(t.confidence * 100, 0)}%</td></tr>`).join("")}
    </tbody></table></div>`;
  A.icons();
  detailMap = new window.AERISMap2D($("dmap"), { layers: { planned: false, frontiers: false } });
  if (mapData) detailMap.set(mapData, { selected: d.id });
  $("detail").querySelectorAll("[data-v]").forEach(b => b.addEventListener("click", async () => {
    const v = b.dataset.v;
    if (v === "verified" && !await A.confirm({ title: `Mark ${d.id} (${d.target}) as verified?`, body: "Confirms you reviewed the evidence. It does not change anything on the vehicle.", confirm: "Mark verified" })) return;
    if (await A.act(b, () => A.api(`/api/detections/${encodeURIComponent(d.id)}/verify`, { method: "POST", body: { verdict: v } }), `${d.id}: ${VERIFY[v][0]}`)) refresh(true);
  }));
}

$("targets").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  filter = b.dataset.t;
  $("targets").querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
  renderList();
});
$("dlist").addEventListener("click", e => {
  const it = e.target.closest("[data-id]");
  if (!it) return;
  selected = it.dataset.id;
  renderList();
  renderDetail();
});
$("dlist").addEventListener("keydown", e => { if (e.key === "Enter") e.target.closest("[data-id]")?.click(); });

async function refresh(force = false) {
  try {
    const [r, m] = await Promise.all([A.api("/api/detections"), A.api("/api/map/current")]);
    items = r.detections;
    mapData = m;
    $("dSource").innerHTML = items.length ? A.sourceTag(r.source) : "";
    if (!$("targets").contains(document.activeElement)) renderTargets(r.targets);
    renderList();
    const sig = items.map(d => d.id + d.verification + d.track.length).join();
    if (selected && (force || sig !== lastSig)) renderDetail();
    else if (selected && detailMap) detailMap.set(mapData, { selected });
    lastSig = sig;
  } catch (e) {
    $("dlist").innerHTML = A.empty(e.message);
  }
}
A.on("detection", () => refresh());
A.onStatus(s => banner($("linkBanner"), s));
refresh();
setInterval(refresh, 3000);
