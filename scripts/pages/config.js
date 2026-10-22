import { banner, renderHealth } from "../aeris-widgets.js";

const A = window.AERIS;
const $ = (id) => document.getElementById(id);
const yes = (v, good = "set", bad = "not set") => v ? `<span style="color:var(--green)">${good}</span>` : `<span style="color:var(--red)">${bad}</span>`;
const kv = rows => rows.map(([k, v]) => `<dt>${A.esc(k)}</dt><dd>${v}</dd>`).join("");

function signBtn() {
  $("cSign").innerHTML = A.token() ? '<i data-lucide="log-out"></i>Sign out' : '<i data-lucide="log-in"></i>Sign in';
  A.icons();
}
$("cSign").onclick = async () => {
  if (A.token()) A.setToken(""); else await A.signIn();
  signBtn();
  load();
};

async function load() {
  try {
    const c = await A.api("/api/system/config");
    const s = A.status;
    const link = s?.link || {};
    $("cLinkState").innerHTML = link.connected ? `<span class="chip s-ok"><span class="dot"></span>Connected</span>` : `<span class="chip s-bad"><span class="dot"></span>Not connected</span>`;
    $("cLink").innerHTML = kv([
      ["Platform", link.platform ? (link.platform === "sitl" ? "PX4 SITL + Gazebo" : "Real drone") : "--"],
      ["Vehicle id", A.esc(link.vehicle_id || "--")],
      ["Last message", A.time(link.last_seen)],
      ["Reported skills", (link.capabilities || []).length ? link.capabilities.map(x => `<span class="tag muted" style="margin:0 4px 4px 0">${A.esc(x)}</span>`).join("") : "--"],
    ]);
    const ips = c.server.lan_addresses.length ? c.server.lan_addresses : ["<this-pc-ip>"];
    $("cUrl").textContent = ips.map(ip => `ws://${ip}:${c.server.port}/ws/drone?token=<DRONE_LINK_TOKEN>`).join("\n");
    const local = ["127.0.0.1", "localhost"].includes(c.server.host);
    $("hostWarn").hidden = false;
    $("hostWarn").className = local ? "banner bad" : "banner warn";
    $("hostWarn").innerHTML = local
      ? '<i data-lucide="triangle-alert"></i>The backend only listens on this computer (HOST=127.0.0.1). The Gazebo PC cannot connect until HOST=0.0.0.0 is set in backend/.env and the backend is restarted.'
      : '<i data-lucide="triangle-alert"></i>The backend is reachable from your network so the Gazebo PC can connect. Anyone on this network can read status; actions still need the operator token. Use a trusted network.';
    $("cSec").innerHTML = kv([
      ["Operator token", yes(c.security.operator_token)],
      ["This browser", A.token() ? '<span style="color:var(--green)">signed in</span>' : "not signed in"],
      ["Mission signing key", yes(c.security.mission_signing_key)],
      ["Vehicle link token", yes(c.security.drone_link_token)],
      ["Direct control", c.security.allow_direct_control ? '<span style="color:var(--red)">ENABLED - bypasses vehicle safety</span>' : '<span style="color:var(--green)">disabled</span>'],
      ["Secrets shown here", "never - only whether they are set"],
    ]);
    $("cLlm").innerHTML = kv([
      ["Endpoint", `<code>${A.esc(c.llm.base_url)}</code>`], ["Model", `<code>${A.esc(c.llm.model)}</code>`],
      ["Timeout", `${c.llm.timeout_s} s`], ["Max tokens", c.llm.max_tokens],
      ["Planning rate limit", `1 request / ${c.mission_limits.plan_min_interval_s} s`],
    ]);
    const llm = s?.components.find(x => x.key === "llm");
    $("cLlmState").innerHTML = llm ? `<span class="chip ${A.stateClass(llm.state)}" title="${A.esc(llm.detail)}"><span class="dot"></span>${A.esc(llm.detail)}</span>` : "";
    const L = c.mission_limits;
    $("cLimits").innerHTML = kv([
      ["Indoor", `${L.min_altitude_m}-${L.indoor.max_altitude_m} m altitude · ${L.indoor.geofence_radius_m} m geofence`],
      ["Outdoor", `${L.min_altitude_m}-${L.outdoor.max_altitude_m} m altitude · ${L.outdoor.geofence_radius_m} m geofence`],
      ["Max steps", L.max_steps], ["Approved mission expires after", `${L.ttl_s} s`], ["Vehicle ACK timeout", `${L.ack_timeout_s} s`],
      ["Frame", "<code>map</code>, origin at takeoff (no GPS fields accepted)"],
    ]);
    $("cFail").innerHTML = kv([["Emergency button", A.esc(c.failsafe.emergency_button)], ["Behaviour", A.esc(c.failsafe.configured_behavior)], ["Limits", A.esc(c.failsafe.limits)]]);
    if (s) renderHealth($("cComps"), { components: s.components.filter(x => x.key !== "llm") });
    A.icons();
  } catch (e) {
    A.toast(e.message, "error");
  }
}
A.onStatus(s => banner($("linkBanner"), s));
signBtn();
load();
setInterval(load, 4000);
