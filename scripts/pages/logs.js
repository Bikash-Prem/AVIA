const A = window.AERIS;
const $ = (id) => document.getElementById(id);
const SEV_CLASS = { debug: "muted", info: "muted", warning: "warn", error: "bad", critical: "bad" };
let open = new Set();
let filled = false;

function params() {
  const p = new URLSearchParams();
  const iso = v => v ? new Date(v).toISOString() : "";
  [["q", $("fQ").value], ["mission_id", $("fMission").value], ["category", $("fCat").value], ["severity", $("fSev").value],
    ["component", $("fComp").value.trim()], ["since", iso($("fSince").value)], ["until", iso($("fUntil").value)]]
    .forEach(([k, v]) => { if (v) p.set(k, v); });
  return p;
}

async function load() {
  try {
    const r = await A.api(`/api/logs?${params()}&limit=800`);
    if (!filled) {
      $("fCat").innerHTML += r.categories.map(c => `<option>${c}</option>`).join("");
      $("fSev").innerHTML += r.severities.map(c => `<option>${c}</option>`).join("");
      filled = true;
    }
    const comps = [...new Set(r.events.map(e => e.component))].sort();
    $("compList").innerHTML = comps.map(c => `<option value="${A.esc(c)}">`).join("");
    $("lCount").textContent = `${r.events.length} event(s)${r.events.length === 800 ? " (latest 800)" : ""}`;
    $("rows").innerHTML = r.events.length ? r.events.map(e => `
      <tr data-id="${e.id}" style="cursor:pointer" tabindex="0">
        <td class="mono small">${new Date(e.timestamp).toLocaleString([], { hour12: false })}</td>
        <td>${A.sourceTag(e.source)}</td><td>${A.esc(e.category)}</td>
        <td><span class="tag ${SEV_CLASS[e.severity]}">${A.esc(e.severity)}</span></td>
        <td class="small">${A.esc(e.component)}</td><td class="mono small">${e.mission_id ? A.esc(e.mission_id.slice(0, 8)) : "-"}</td>
        <td>${A.esc(e.message)}${open.has(String(e.id)) && Object.keys(e.data || {}).length ? `<pre class="json" style="margin-top:6px">${A.esc(JSON.stringify(e.data, null, 2))}</pre>` : ""}</td></tr>`).join("")
      : `<tr><td colspan="7">${A.empty("No events match these filters.")}</td></tr>`;
  } catch (e) {
    $("rows").innerHTML = `<tr><td colspan="7">${A.empty(e.message)}</td></tr>`;
  }
}

async function loadMissions() {
  try {
    const r = await A.api("/api/missions?limit=100");
    const cur = $("fMission").value;
    $("fMission").innerHTML = '<option value="">All missions</option>' + r.missions.map(m =>
      `<option value="${A.esc(m.mission_id)}">${A.esc(m.mission_id.slice(0, 8))} · ${A.esc(m.state)} · ${A.esc((m.goal || m.task).slice(0, 40))}</option>`).join("");
    $("fMission").value = cur;
  } catch { /* ignore */ }
}

$("rows").addEventListener("click", e => {
  const tr = e.target.closest("tr[data-id]");
  if (!tr) return;
  open.has(tr.dataset.id) ? open.delete(tr.dataset.id) : open.add(tr.dataset.id);
  load();
});
$("fApply").onclick = load;
$("filters").addEventListener("keydown", e => { if (e.key === "Enter") load(); });
$("fClear").onclick = () => { ["fQ", "fComp", "fSince", "fUntil"].forEach(id => { $(id).value = ""; }); ["fMission", "fCat", "fSev"].forEach(id => { $(id).value = ""; }); load(); };
const exp = fmt => { const p = params(); p.set("format", fmt); location.href = `${A.origin}/api/logs/export?${p}`; };
$("exJson").onclick = () => exp("json");
$("exCsv").onclick = () => exp("csv");
$("exReport").onclick = () => { location.href = `${A.origin}/api/experiments/report`; };

load();
loadMissions();
setInterval(() => { if ($("fLive").checked) load(); }, 3000);
setInterval(loadMissions, 10000);
