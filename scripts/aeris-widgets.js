/* Reusable AERIS widgets (ES module). */
const A = window.AERIS;

export function stepLabel(step) {
  const p = step.params || {};
  const n = (v, d = 1) => A.num(v, d);
  const t = A.esc(p.target || "");
  switch (step.skill) {
    case "takeoff": return `Take off to ${n(p.altitude_m)} m`;
    case "search": return `Search for “${t}” within ${n(p.radius_m)} m` + (p.pattern && p.pattern !== "auto" ? ` (${A.esc(p.pattern)})` : "") + (p.duration_s ? ` for ${p.duration_s} s` : "") + (p.altitude_m ? ` at ${n(p.altitude_m)} m` : "");
    case "inspect": return `Inspect “${t}”` + (p.max_count ? ` (up to ${p.max_count})` : "") + (p.standoff_m ? ` at ${n(p.standoff_m)} m standoff` : "");
    case "count": return `Count “${t}” within ${n(p.radius_m)} m`;
    case "capture": return `Capture photo${p.label ? ` “${A.esc(p.label)}”` : ""}`;
    case "record_landmark": return `Record landmark${p.label ? ` “${A.esc(p.label)}”` : ""}`;
    case "goto": return `Fly to x ${n(p.x_m)} m, y ${n(p.y_m)} m${p.z_m != null ? `, z ${n(p.z_m)} m` : ""}`;
    case "move": return `Move Δx ${n(p.dx_m)} m, Δy ${n(p.dy_m)} m${p.dz_m ? `, Δz ${n(p.dz_m)} m` : ""}`;
    case "orbit": return `Orbit, radius ${n(p.radius_m)} m${p.laps ? ` × ${p.laps}` : ""}`;
    case "square": return `Square pattern, side ${n(p.side_m)} m`;
    case "hold": return `Hold position ${n(p.duration_s, 0)} s`;
    case "relocalize": return "Re-localize";
    case "return": return "Return to takeoff point";
    case "land": return "Land";
    default: return `${A.esc(step.skill)} ${A.esc(JSON.stringify(p))}`;
  }
}

export function banner(el, status) {
  if (!el) return;
  if (!status) {
    el.hidden = false;
    el.className = "banner bad";
    el.innerHTML = '<i data-lucide="wifi-off"></i>Backend unreachable. Data on this page is stale.';
  } else if (!status.link.connected) {
    el.hidden = false;
    el.className = "banner warn";
    el.innerHTML = '<i data-lucide="unplug"></i><span><b>No vehicle connected.</b> Start the mission executor next to PX4 SITL + Gazebo (or on the drone). You can still plan missions; approval needs a connected vehicle. <a href="config.html">Connection details</a></span>';
  } else {
    el.hidden = true;
  }
  A.icons();
}

export function renderHealth(el, status) {
  if (!status) { el.innerHTML = A.empty("Backend offline - component status unknown"); return; }
  const label = { ok: "Healthy", degraded: "Degraded", failed: "Failed", unknown: "No report" };
  el.innerHTML = status.components.map(c => `
    <div class="row" style="justify-content:space-between;gap:10px;padding:6px 2px;border-bottom:1px solid var(--line)">
      <span class="row" style="gap:8px"><span class="dot ${A.stateClass(c.state)}"></span>${A.esc(c.name)}</span>
      <span class="chip ${A.stateClass(c.state)}" title="${A.esc(c.detail)}">${label[c.state] || A.esc(c.state)}</span>
    </div>`).join("");
}

export function missionSpecHTML(m) {
  const list = (items) => items && items.length ? `<ul>${items.map(i => `<li>${A.esc(i)}</li>`).join("")}</ul>` : '<div class="dim small">None stated</div>';
  const errors = (m.errors || []).length ? `<div class="banner bad"><i data-lucide="octagon-alert"></i><div><b>Validation failed - cannot be approved.</b><ul style="margin:4px 0 0;padding-left:16px">${m.errors.map(e => `<li>${A.esc(e)}</li>`).join("")}</ul></div></div>` : "";
  return `
    ${errors}
    <div class="item"><div class="row"><span class="small muted">Goal</span><span class="spacer"></span>
      <span class="tag muted">${A.esc(m.environment || "indoor")}</span>
      ${(m.targets || []).map(t => `<span class="tag warn">target: ${A.esc(t)}</span>`).join("")}</div>
      <div style="font-weight:600;margin-top:4px">${A.esc(m.goal || "--")}</div>
      ${m.reasoning_summary ? `<div class="small muted" style="margin-top:6px"><i data-lucide="sparkles" style="width:13px;height:13px;vertical-align:-2px"></i> ${A.esc(m.reasoning_summary)}</div>` : ""}</div>
    <div class="spec">
      <section><h4>Objectives</h4>${list(m.objectives)}</section>
      <section><h4>Constraints</h4>${list(m.constraints)}</section>
      <section><h4>Priority order</h4>${m.priority_order?.length ? `<ol style="margin:0;padding-left:18px;font-size:13px">${m.priority_order.map(i => `<li>${A.esc(i)}</li>`).join("")}</ol>` : '<div class="dim small">None stated</div>'}</section>
      <section><h4>Required capabilities</h4>${(m.required_capabilities || []).length ? m.required_capabilities.map(c => `<span class="tag muted" style="margin:0 4px 4px 0">${A.esc(c)}</span>`).join("") : '<div class="dim small">None stated</div>'}</section>
      <section><h4>Success criteria</h4>${list(m.success_criteria)}</section>
      <section><h4>Safety constraints</h4>${list(m.safety_constraints)}</section>
      <section><h4>Return requirement</h4><div style="font-size:13px">${A.esc(m.return_requirement || "Not stated")}</div></section>
      <section><h4>Hard limits (${A.esc(m.environment || "indoor")})</h4><div class="small">Altitude ${m.limits?.min_altitude_m}-${m.limits?.max_altitude_m} m · geofence ${m.limits?.geofence_radius_m} m · frame <code>${A.esc(m.frame)}</code></div></section>
    </div>
    <h3 style="margin-top:4px">Execution steps</h3>
    <div class="steps">${(m.steps || []).map((s, i) => `
      <div class="step ${m.state === "COMPLETE" || m.active_step > i ? "completed" : m.active_step === i && m.state === "EXECUTING" ? "active" : ""}" data-step="${i}"><span class="n">${i + 1}</span><span>${stepLabel(s)}</span><code class="dim">${A.esc(s.skill)}</code></div>`).join("")}</div>`;
}

/** Shared loader for /api/map/current so several widgets on a page reuse one request. */
export async function loadMap() {
  return A.api("/api/map/current");
}

export function emptyOverlay(el, text) {
  if (!el) return;
  el.hidden = !text;
  el.textContent = text || "";
}
