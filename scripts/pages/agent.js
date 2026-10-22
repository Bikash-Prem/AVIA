import { banner, stepLabel } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
let skills = [];

function renderMission(m) {
  if (!m) {
    $("agMission").textContent = "No active mission";
    $("agGoal").textContent = "Idle - waiting for an approved mission";
    $("agTargets").textContent = "";
    $("graph").innerHTML = A.empty("The task graph appears when a mission is running.");
    $("agActive").textContent = "--";
    $("agDone").innerHTML = $("agPending").innerHTML = '<span class="dim">-</span>';
    return;
  }
  const at = m.state === "COMPLETE" ? m.steps.length : m.active_step ?? -1;
  const status = i => (i < at ? "completed" : i === at ? "active" : "pending");
  $("agMission").textContent = `Mission ${m.mission_id.slice(0, 8)} · ${A.human(m.state)}`;
  $("agGoal").textContent = m.goal || "--";
  $("agTargets").textContent = (m.targets || []).length ? `Targets: ${m.targets.join(", ")} · ${m.environment}` : m.environment || "";
  $("graph").innerHTML = m.steps.map((st, i) => `${i ? '<span class="arrow">→</span>' : ""}<span class="node ${status(i) === "completed" ? "done" : status(i) === "active" ? "now" : ""}" title="${A.esc(stepLabel(st))}">${i + 1}. ${A.esc(st.skill)}</span>`).join("");
  const active = m.steps[at];
  $("agActive").innerHTML = active ? `<b>${A.esc(active.skill)}</b><br>${stepLabel(active)}${m.progress != null ? `<br><span class="dim">${A.num(m.progress * 100, 0)}% done</span>` : ""}` : "--";
  const done = m.steps.map((st, i) => [st, i]).filter(([, i]) => status(i) === "completed");
  $("agDone").innerHTML = done.length ? done.map(([st]) => `<div class="row"><span class="dot s-ok"></span>${A.esc(st.skill)}</div>`).join("") : '<span class="dim">-</span>';
  const pend = m.steps.map((st, i) => [st, i]).filter(([, i]) => status(i) === "pending");
  $("agPending").innerHTML = pend.length ? pend.map(([st]) => `<div class="row"><span class="dot s-off"></span>${A.esc(st.skill)}</div>`).join("") : '<span class="dim">-</span>';
}

async function refreshEvents() {
  try {
    const [rep, warn, ms] = await Promise.all([A.api("/api/logs?q=replan&limit=20"), A.api("/api/logs?severity=warning&limit=60"),
      A.api("/api/missions?limit=50")]);
    const li = e => `<li><span class="t">${A.time(e.timestamp)}</span><span class="d" style="background:var(--${e.severity === "warning" ? "amber" : e.severity === "info" ? "cyan" : "red"})"></span><span>${A.esc(e.message)} <span class="dim small">· ${A.esc(e.component)}</span></span></li>`;
    $("agReplan").innerHTML = rep.events.length ? rep.events.map(li).join("") : '<li class="dim small">No replanning events reported.</li>';
    const faults = warn.events.filter(e => e.category !== "audit");
    $("agFailed").innerHTML = faults.length ? faults.slice(0, 15).map(li).join("") : '<li class="dim small">No faults or warnings.</li>';
    $("missions").innerHTML = ms.missions.length ? ms.missions.map(m => `<tr>
      <td class="mono">${A.esc(m.mission_id.slice(0, 8))}</td><td class="small">${A.esc(m.task)}</td>
      <td>${(m.targets || []).map(t => `<span class="tag warn">${A.esc(t)}</span>`).join(" ") || "-"}</td>
      <td>${A.esc(m.environment || "")}</td><td>${m.steps.length}</td>
      <td><span class="chip ${A.stateClass(m.state)}">${A.human(m.state)}</span></td><td class="mono small">${A.time(m.created_at)}</td></tr>`).join("")
      : `<tr><td colspan="7">${A.empty("No missions planned yet.")}</td></tr>`;
  } catch { /* ignore */ }
}

function renderSkills(r) {
  $("skNote").textContent = !r.vehicle_connected ? "No vehicle connected - support unknown"
    : r.vehicle_capabilities ? `Vehicle supports ${r.vehicle_capabilities.length} skills` : "Vehicle did not report capabilities";
  $("skills").innerHTML = skills.map(s => `<tr>
    <td><b>${A.esc(s.name)}</b></td>
    <td class="small" style="min-width:220px">${A.esc(s.description)}</td>
    <td class="small mono">${Object.keys(s.params).length ? Object.entries(s.params).map(([k, v]) => `${A.esc(k)}: ${A.esc(v)}`).join("<br>") : "-"}</td>
    <td class="small">${s.preconditions.map(A.esc).join("<br>") || "-"}</td>
    <td class="mono">${s.timeout_s} s</td>
    <td>${s.vehicle_supported === true ? '<span class="tag live">supported</span>' : s.vehicle_supported === false ? '<span class="tag bad">not supported</span>' : '<span class="tag muted">unknown</span>'}</td>
    <td>${s.eligible ? `<button class="btn sm" data-run="${A.esc(s.name)}"><i data-lucide="play"></i>Execute</button>` : ""}</td></tr>`).join("");
  A.icons();
}

$("skills").addEventListener("click", async e => {
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const s = skills.find(x => x.name === b.dataset.run);
  const example = {};
  Object.entries(s.params).forEach(([k, v]) => { if (v.startsWith("required")) example[k] = ["target", "label"].includes(k) ? "" : 1.5; });
  const m = A.modal(`<h2>Execute ${A.esc(s.name)}</h2>
    <p class="small muted">${A.esc(s.description)}<br>Preconditions: ${s.preconditions.map(A.esc).join(", ") || "none"}</p>
    <label class="field">Parameters (JSON)<textarea id="skParams" rows="4" class="mono">${A.esc(JSON.stringify(example))}</textarea></label>
    <p class="small">Sent as a validated one-step mission to the connected vehicle.</p>
    <p class="small" id="skErr" style="color:var(--red)"></p>
    <div class="actions"><button class="btn ghost" data-x>Cancel</button><button class="btn primary" id="skGo">Execute skill</button></div>`);
  m.el.querySelector("#skGo").onclick = async () => {
    let params;
    try { params = JSON.parse(m.el.querySelector("#skParams").value || "{}"); } catch { m.el.querySelector("#skErr").textContent = "Parameters are not valid JSON"; return; }
    try {
      await A.api("/api/skills/execute", { method: "POST", body: { skill: s.name, params } });
      m.close();
      A.toast(`${s.name} sent to vehicle`, "success");
    } catch (err) {
      m.el.querySelector("#skErr").textContent = err.message;
    }
  };
});

async function loadSkills() {
  try {
    const r = await A.api("/api/skills");
    skills = r.skills;
    renderSkills(r);
  } catch (e) {
    $("skills").innerHTML = `<tr><td colspan="7">${A.empty(e.message)}</td></tr>`;
  }
}

A.on("mission_update", m => renderMission(["COMPLETE", "ABORTED", "CANCELLED"].includes(m.state) ? null : m));
A.on("drone_link", loadSkills);
A.onStatus(s => { banner($("linkBanner"), s); if (s) renderMission(s.mission); });
loadSkills();
refreshEvents();
setInterval(refreshEvents, 3000);
setInterval(loadSkills, 10000);
