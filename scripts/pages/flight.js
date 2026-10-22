import { banner, stepLabel } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
const map = new window.AERISMap2D($("trajMap"), { layers: { frontiers: false, labels: false } });

const ACTIONS = {
  takeoff: { title: "Take off?", body: "A one-step takeoff mission is validated and sent to the vehicle.", danger: true },
  hold: { title: "Pause the mission?", body: "The vehicle holds position until you resume.", danger: false },
  resume: { title: "Resume the mission?", body: "The executor continues from the current step.", danger: false },
  return: { title: "Return to the takeoff point?", body: "The vehicle abandons the remaining steps and flies back by a safe route.", danger: true },
  land: { title: "Land at the current position?", body: "The vehicle descends where it is.", danger: true },
  abort: { title: "Abort the mission?", body: "The mission ends; the vehicle follows its abort policy.", danger: true },
  emergency: { title: "Run the emergency procedure?", body: "", danger: true },
};
let config = null;

function gate(s) {
  const link = s?.link;
  $("ctlScope").innerHTML = !link?.connected ? '<span class="tag muted">No vehicle</span>'
    : link.platform === "hardware" ? '<span class="tag bad">Real drone</span>' : '<span class="tag sim">Gazebo SITL</span>';
  document.querySelectorAll("[data-act]").forEach(b => { b.disabled = !link?.connected; });
  $("ctlDisabled").hidden = Boolean(link?.connected);
  $("ctlDisabled").textContent = "Controls are disabled until a vehicle is connected.";
}

document.querySelectorAll("[data-act]").forEach(btn => btn.addEventListener("click", async () => {
  const act = btn.dataset.act, info = ACTIONS[act];
  let body = info.body;
  if (act === "emergency") {
    body = `<p>Sends <code>abort</code>. <b>Behaviour:</b> ${A.esc(config?.failsafe.configured_behavior || "the vehicle's failsafe policy")}</p>
      <p class="small">${A.esc(config?.failsafe.limits || "")}</p>`;
  }
  const scope = A.status?.link.platform === "hardware" ? '<p><span class="tag bad">REAL DRONE</span></p>' : '<p><span class="tag sim">Gazebo SITL</span></p>';
  if (!await A.confirm({ title: info.title, body: scope + body, confirm: info.title.replace("?", ""), danger: info.danger })) return;
  if (act === "takeoff") {
    await A.act(btn, () => A.api("/api/flight/takeoff", { method: "POST", body: { altitude_m: Number($("toAlt").value) } }), "Takeoff mission sent");
  } else {
    await A.act(btn, () => A.api("/api/drone/request", { method: "POST", body: { action: act } }), `${A.human(act)} request sent`);
  }
}));

function renderTelemetry(t) {
  if (!t) return;
  const p = t.pose, v = t.velocity || {};
  $("fsSource").innerHTML = A.sourceTag(A.status?.link.platform);
  $("fsAge").textContent = t.received_at ? `updated ${A.time(t.received_at)}` : "";
  $("fMode").textContent = t.flight_mode || "--";
  $("fArmed").textContent = `${t.armed ? "Armed" : t.armed === false ? "Disarmed" : "--"} · ${t.in_air ? "airborne" : t.in_air === false ? "on ground" : "--"}`;
  $("fPos").textContent = `${A.num(p.x, 2)}, ${A.num(p.y, 2)}, ${A.num(p.z, 2)}`;
  const speed = Math.hypot(v.vx || 0, v.vy || 0);
  $("fVel").textContent = v.vx != null ? `${A.num(speed, 2)} m/s` : "--";
  $("fVelV").textContent = v.vx != null ? `vx ${A.num(v.vx, 2)} vy ${A.num(v.vy, 2)} vz ${A.num(v.vz, 2)}` : "--";
  $("fAlt").textContent = `${A.num(p.z, 2)} m`;
  if (t.battery_pct != null) {
    $("fBat").textContent = `${A.num(t.battery_pct, 0)}%`;
    $("fBatBar").style.width = `${t.battery_pct}%`;
    $("fBatBar").style.background = t.battery_pct < 25 ? "var(--red)" : t.battery_pct < 45 ? "var(--amber)" : "var(--green)";
  }
  if (t.localization) {
    $("fLoc").textContent = `${A.num(t.localization.confidence * 100, 0)}%`;
    $("fLoc").style.color = t.localization.confidence < 0.6 ? "var(--amber)" : "";
    $("fLocSub").textContent = `σ ${A.num(t.localization.sigma_m, 2)} m`;
  }
  $("fYaw").textContent = `${A.num((p.yaw * 180) / Math.PI, 0)}°`;
}

function renderMission(m) {
  $("fPhase").textContent = m ? A.human(m.state) : "Idle";
  $("fMission").textContent = m ? `Mission ${m.mission_id.slice(0, 8)}` : "No mission";
  $("execSteps").innerHTML = m ? m.steps.map((st, i) => {
    const cls = m.state === "COMPLETE" || m.active_step > i ? "completed" : m.active_step === i ? "active" : "";
    return `<div class="step ${cls}"><span class="n">${i + 1}</span><span>${stepLabel(st)}</span><span class="small dim">${cls || "pending"}</span></div>`;
  }).join("") : A.empty("No mission running.");
}

A.on("telemetry", renderTelemetry);
A.on("mission_update", m => renderMission(["COMPLETE", "ABORTED", "CANCELLED"].includes(m.state) ? null : m));
A.onStatus(s => {
  banner($("linkBanner"), s);
  gate(s);
  if (!s) return;
  renderTelemetry(s.telemetry);
  renderMission(s.mission);
});

async function refreshMap() {
  try {
    const d = await A.api("/api/map/current");
    $("trajEmpty").hidden = Boolean(d.telemetry);
    $("trajEmpty").textContent = d.connected ? "Waiting for telemetry…" : "No vehicle connected.";
    map.set(d);
  } catch { /* status bar shows backend state */ }
}
setInterval(refreshMap, 1000);
refreshMap();

A.api("/api/system/config").then(c => {
  config = c;
  const L = c.mission_limits;
  $("failsafe").innerHTML = `
    <dt>Emergency button</dt><dd>${A.esc(c.failsafe.emergency_button)}</dd>
    <dt>Behaviour</dt><dd>${A.esc(c.failsafe.configured_behavior)}</dd>
    <dt>Limits</dt><dd>${A.esc(c.failsafe.limits)}</dd>
    <dt>Indoor limits</dt><dd>${L.min_altitude_m}-${L.indoor.max_altitude_m} m · ${L.indoor.geofence_radius_m} m geofence</dd>
    <dt>Outdoor limits</dt><dd>${L.min_altitude_m}-${L.outdoor.max_altitude_m} m · ${L.outdoor.geofence_radius_m} m geofence</dd>`;
}).catch(e => { $("failsafe").innerHTML = `<dt>Unavailable</dt><dd>${A.esc(e.message)}</dd>`; });
