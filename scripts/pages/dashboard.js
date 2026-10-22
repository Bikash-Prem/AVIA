import { banner, missionSpecHTML, renderHealth, stepLabel } from "../aeris-widgets.js";
import { createDroneWidget } from "../aeris-drone3d.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);

// Examples only seed the input box; the planner handles any task.
const EXAMPLES = [
  "Go into the classroom, search for students, count them and come back.",
  "Take off to 5 m in the open ground, find all the trees within 40 m and return.",
  "Search the corridor for a red backpack and take a photo if you find it.",
  "Take off, hover for 10 seconds and land.",
];

const map = new window.AERISMap2D($("map"));
const drone = createDroneWidget($("droneWidget"), $("droneReadout"));
let current = null;   // mission record shown in the preview
let context = null;   // clarification conversation sent with the next instruction

// ---------------------------------------------------------------- map + live status
async function refreshMap() {
  try {
    const d = await A.api("/api/map/current");
    $("mapSource").innerHTML = d.connected ? A.sourceTag(d.source) : "";
    $("mapEmpty").hidden = Boolean(d.telemetry || d.map);
    if (!d.connected) $("mapEmpty").textContent = "No vehicle connected.";
    else if (!d.telemetry && !d.map) $("mapEmpty").textContent = "Vehicle connected - waiting for telemetry and map…";
    map.set(d);
  } catch (e) {
    $("mapEmpty").hidden = false;
    $("mapEmpty").textContent = e.message;
  }
}
refreshMap();
setInterval(refreshMap, 1000);

function renderTelemetry(t, source) {
  $("msSource").innerHTML = t ? A.sourceTag(source) : "";
  drone.update(t || null);
  if (!t) return;
  const p = t.pose;
  $("stAlt").textContent = `${A.num(p.z, 1)} m`;
  $("stMode").textContent = `${t.flight_mode || "--"}${t.in_air ? " · airborne" : t.in_air === false ? " · on ground" : ""}`;
  if (t.battery_pct != null) {
    $("stBattery").textContent = `${A.num(t.battery_pct, 0)}%`;
    $("stBatteryBar").style.width = `${t.battery_pct}%`;
    $("stBatteryBar").style.background = t.battery_pct < 25 ? "var(--red)" : t.battery_pct < 45 ? "var(--amber)" : "var(--green)";
  }
  if (t.localization) {
    $("stLoc").textContent = `${A.num(t.localization.confidence * 100, 0)}%`;
    $("stLoc").style.color = t.localization.confidence < 0.6 ? "var(--amber)" : "";
    $("stSigma").textContent = `σ ${A.num(t.localization.sigma_m, 2)} m`;
  }
  $("stDist").textContent = `${A.num(Math.hypot(p.x, p.y), 1)} m`;
  $("stPos").textContent = `x ${A.num(p.x, 1)} · y ${A.num(p.y, 1)}`;
}

function renderMissionStatus(m) {
  if (!m) {
    $("stId").textContent = "--";
    $("stState").textContent = "No active mission";
    $("stStep").textContent = "--";
    $("stProgress").textContent = "--";
    $("stElapsed").textContent = "0:00";
    $("stTargets").textContent = "--";
    return;
  }
  $("stId").textContent = m.mission_id.slice(0, 8);
  $("stState").textContent = `State: ${A.human(m.state)}`;
  const step = m.steps?.[m.active_step];
  $("stStep").innerHTML = step ? `${m.active_step + 1}/${m.steps.length} · ${stepLabel(step)}` : "--";
  $("stProgress").textContent = m.progress != null ? `${A.num(m.progress * 100, 0)}% of step` : "--";
  const sent = m.history?.find(h => h.state === "SENT");
  $("stElapsed").textContent = sent ? A.dur((Date.now() - new Date(sent.at).getTime()) / 1000) : "0:00";
  $("stTargets").textContent = (m.targets || []).length ? `targets: ${m.targets.join(", ")}` : "--";
}

A.on("telemetry", t => renderTelemetry(t, A.status?.link.platform));
A.onStatus(status => {
  banner($("linkBanner"), status);
  renderHealth($("health"), status);
  if (!status) return;
  renderTelemetry(status.telemetry, status.link.platform);
  renderMissionStatus(status.mission);
  $("stDet").textContent = status.detections;
  if (status.mission && (!current || current.mission_id === status.mission.mission_id)) renderPlan(status.mission);
});

// ---------------------------------------------------------------- commander
const chat = $("chat");
function say(who, text, cls) {
  const div = document.createElement("div");
  div.className = `msg ${cls}`;
  div.innerHTML = cls === "sys" ? A.esc(text) : `<div class="who">${A.esc(who)}</div>${A.esc(text)}`;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  return div;
}

$("suggestions").innerHTML = EXAMPLES.map((e, i) => `<button class="btn sm ghost" data-i="${i}" title="${A.esc(e)}">${A.esc(e.length > 46 ? e.slice(0, 44) + "…" : e)}</button>`).join("");
$("suggestions").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (b) { $("taskInput").value = EXAMPLES[b.dataset.i]; $("taskInput").focus(); }
});

function renderPlan(m) {
  current = m;
  if (!m) {
    $("planView").innerHTML = A.empty("The structured mission appears here after the planner responds.");
    A.setChip("planState", "s-off", "No plan");
    $("approveBtn").disabled = $("cancelBtn").disabled = true;
    return;
  }
  const last = (m.history || []).slice(-1)[0];
  $("planView").innerHTML = missionSpecHTML(m) + `
    <h3 style="margin-top:6px">Mission timeline</h3>
    <ul class="timeline">${(m.history || []).map(h => `<li><span class="t">${A.time(h.at)}</span><span class="d" style="background:var(--${{ "s-ok": "green", "s-warn": "amber", "s-bad": "red", "s-sim": "cyan" }[A.stateClass(h.state)] || "dim"})"></span>
      <span><b>${A.human(h.state)}</b> <span class="muted">${A.esc(h.detail)}</span></span></li>`).join("")}</ul>`;
  A.setChip("planState", A.stateClass(m.state), A.human(m.state), last?.detail || "");
  $("approveBtn").disabled = m.state !== "DRAFT";
  $("cancelBtn").disabled = ["COMPLETE", "ABORTED", "REJECTED", "REJECTED_BY_DRONE", "CANCELLED", "EXPIRED"].includes(m.state);
  A.icons();
}

async function plan(text) {
  $("sendBtn").disabled = true;
  say("Operator", text, "op");
  const pending = say("Planner", "Gemma 4 is planning the mission… (about 1-3 min on a CPU-only machine)", "ai");
  try {
    const r = await A.api("/api/missions/plan", { method: "POST", body: { text, context } });
    if (r.status === "needs_clarification") {
      pending.innerHTML = `<div class="who">Planner · clarification needed</div>${A.esc(r.question)}`;
      context = `${context ? context + "\n" : ""}Operator: ${text}\nPlanner asked: ${r.question}`;
      return;
    }
    context = null;
    const m = r.mission;
    pending.innerHTML = `<div class="who">Planner</div>${A.esc(m.reasoning_summary || "Mission drafted.")}\n\n${m.steps.length} steps · ${r.status === "draft" ? "passed validation - review and approve to send it to the vehicle." : "failed validation - see the errors in the plan."}`;
    renderPlan(m);
  } catch (e) {
    pending.innerHTML = `<div class="who">Planner · error</div>${A.esc(e.message)}`;
    pending.style.borderColor = "var(--red)";
  } finally {
    $("sendBtn").disabled = false;
  }
}

$("sendBtn").addEventListener("click", () => {
  const text = $("taskInput").value.trim();
  if (!text) { A.toast("Type a command first.", "warn"); $("taskInput").focus(); return; }
  $("taskInput").value = "";
  plan(text);
});
$("taskInput").addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("sendBtn").click(); });
$("resetChat").addEventListener("click", () => {
  context = null;
  chat.innerHTML = '<div class="msg sys">New conversation. Earlier clarifications are forgotten.</div>';
});

$("approveBtn").addEventListener("click", async () => {
  if (!current) return;
  const link = A.status?.link || {};
  if (!link.connected) { A.toast("No vehicle connected - start the mission executor first.", "error"); return; }
  const target = link.platform === "hardware" ? '<span class="tag bad">REAL DRONE</span>' : '<span class="tag sim">Gazebo SITL</span>';
  const ok = await A.confirm({
    title: "Approve and send this mission?",
    body: `<p>${current.steps.length} steps: ${current.steps.map(s => A.esc(s.skill)).join(" → ")}</p>
      <p>Vehicle: ${target} ${A.esc(link.vehicle_id || "")}. The vehicle re-validates the mission and its safety supervisor stays in control.</p>`,
    confirm: "Approve and send", danger: link.platform === "hardware",
  });
  if (!ok) return;
  const m = await A.act($("approveBtn"), () => A.api("/api/missions/approve", { method: "POST", body: { mission_id: current.mission_id } }), "Mission sent to vehicle");
  if (m) { renderPlan(m); say("", `Mission ${m.mission_id.slice(0, 8)} approved and sent.`, "sys"); }
});

$("cancelBtn").addEventListener("click", async () => {
  if (!current) return;
  if (current.state !== "DRAFT" && !await A.confirm({ title: "Cancel the running mission?", body: "The vehicle stops the mission and follows its failsafe policy.", confirm: "Cancel mission", danger: true })) return;
  const m = await A.act($("cancelBtn"), () => A.api("/api/missions/cancel", { method: "POST", body: { mission_id: current.mission_id } }), "Mission cancelled");
  if (m) renderPlan(m);
});

A.on("mission_update", m => {
  if (!current || m.mission_id === current.mission_id) renderPlan(m);
  renderMissionStatus(["COMPLETE", "ABORTED", "CANCELLED", "REJECTED_BY_DRONE", "ACK_TIMEOUT"].includes(m.state) ? null : m);
});

// ---------------------------------------------------------------- timeline
async function refreshTimeline() {
  const id = current?.mission_id || A.status?.mission_id;
  try {
    const q = id ? `?mission_id=${encodeURIComponent(id)}&limit=400` : "?limit=200";
    const r = await A.api(`/api/logs${q}`);
    const items = r.events.filter(e => !["vlm", "latency"].includes(e.category)).slice(0, 40);
    $("timeline").innerHTML = items.length ? items.map(e => `
      <li><span class="t">${A.time(e.timestamp)}</span><span class="d" style="background:var(--${{ critical: "red", error: "red", warning: "amber" }[e.severity] || "cyan"})"></span>
      <span>${A.esc(e.message)} <span class="dim small">· ${A.esc(e.component)}</span></span></li>`).join("")
      : '<li class="dim small">No mission events yet.</li>';
  } catch { /* keep last */ }
}
refreshTimeline();
setInterval(refreshTimeline, 2500);
