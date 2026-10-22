if (window.lucide) {
  lucide.createIcons();
}

/* ================= DYNAMIC CLOCK ================= */

/* ================= SETTINGS DROPDOWN ================= */

const settingsToggle = document.getElementById('settingsToggle');
const settingsSubmenu = document.getElementById('settingsSubmenu');

if (settingsToggle && settingsSubmenu) {
  settingsToggle.addEventListener('click', () => {
    settingsToggle.classList.toggle('open');
    settingsSubmenu.classList.toggle('open');
  });
}

/* ================= DYNAMIC CLOCK ================= */

function updateClock() {
  const now = new Date();

  const time = now.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit'
  });

  document.getElementById('clock').innerText = time;
}

setInterval(updateClock, 1000);
updateClock();

/* ================= REAL-TIME TELEMETRY FROM BACKEND ================= */

const API_BASE_URL = window.location.origin && window.location.origin !== 'null'
  ? window.location.origin
  : 'http://127.0.0.1:8000';

const API_URL = API_BASE_URL;
const WS_URL = API_BASE_URL.replace(/^http/, 'ws');

let isConnected = false; // Track drone connection state
let latestMission = null;
let clarificationContext = null; // earlier task + LLM question, sent with the answer

const connectDroneBtn = document.getElementById("connectDroneBtn");

function updateConnectButton(connected, loading = false) {
  if (!connectDroneBtn) return;

  connectDroneBtn.disabled = loading;
  connectDroneBtn.textContent = loading
    ? (connected ? "Disconnecting..." : "Connecting...")
    : (connected ? "Disconnect Drone" : "Connect Drone");

  connectDroneBtn.classList.toggle("disconnect", connected);
}

function getResponseMessage(error, fallbackMessage) {
  if (error && typeof error === 'object' && error.detail) {
    return error.detail;
  }

  return fallbackMessage;
}

function updateConnectionUI(connected) {
  isConnected = connected;
  const statusLine = document.getElementById("connectionStatusLine");
  const latencyContainer = document.getElementById("latencyContainer");
  const disconnectedMessage = document.getElementById("disconnectedMessage");
  const connectionStatus = document.getElementById("connectionStatus");
  const connectionDot = document.getElementById("connectionDot");
  const droneStatusCards = document.getElementById("droneStatusCards");
  const cameraCard = document.getElementById("cameraCard");
  const commandCard = document.getElementById("commandCard");
  const telemetryCard = document.getElementById("telemetryCard");

  if (connected) {
    // Show connected status
    if (statusLine) statusLine.style.display = "block";
    if (latencyContainer) latencyContainer.style.display = "flex";
    if (disconnectedMessage) {
      disconnectedMessage.style.display = "none";
      disconnectedMessage.innerText = "No Drone Connected";
    }
    if (droneStatusCards) droneStatusCards.style.display = "contents";
    if (cameraCard) cameraCard.style.display = "block";
    if (commandCard) commandCard.style.display = "block";
    if (telemetryCard) telemetryCard.style.display = "block";
    if (connectionStatus) {
      connectionStatus.innerText = "Connected";
      connectionStatus.style.color = "#16a34a";
    }
    if (connectionDot) {
      connectionDot.style.color = "#16a34a";
    }
    updateConnectButton(true);
  } else {
    // Show disconnected status
    if (statusLine) statusLine.style.display = "none";
    if (latencyContainer) latencyContainer.style.display = "none";
    if (disconnectedMessage) disconnectedMessage.style.display = "block";
    if (droneStatusCards) droneStatusCards.style.display = "none";
    if (cameraCard) cameraCard.style.display = "none";
    if (commandCard) commandCard.style.display = "block";
    if (telemetryCard) telemetryCard.style.display = "none";
    if (connectionStatus) {
      connectionStatus.innerText = "Disconnected";
      connectionStatus.style.color = "#ef4444";
    }
    if (connectionDot) {
      connectionDot.style.color = "#ef4444";
    }
    updateConnectButton(false);
  }
}

function setConnectionError(message) {
  const disconnectedMessage = document.getElementById("disconnectedMessage");
  if (disconnectedMessage) {
    disconnectedMessage.style.display = "block";
    disconnectedMessage.innerText = message || "No Drone Connected";
  }
}

function showNotice(message, type = "info") {
  let notice = document.getElementById("dashboardNotice");
  if (!notice) {
    notice = document.createElement("div");
    notice.id = "dashboardNotice";
    notice.className = "dashboard-notice";
    const main = document.querySelector(".main");
    if (main) main.prepend(notice);
  }

  notice.textContent = message;
  notice.className = `dashboard-notice ${type}`;
  window.clearTimeout(showNotice.timer);
  showNotice.timer = window.setTimeout(() => {
    notice.classList.remove("show");
  }, 4200);
  requestAnimationFrame(() => notice.classList.add("show"));
}

function formatNumber(value, fallback = 0) {
  const num = Number(value);
  return Number.isFinite(num) ? num : fallback;
}

function updateTelemetryUI(data) {
  const altitude = formatNumber(data.position?.z ?? data.altitude_m ?? data.relative_altitude_m);
  const vx = formatNumber(data.velocity?.x);
  const vy = formatNumber(data.velocity?.y);
  const vz = formatNumber(data.velocity?.z);
  const speed = formatNumber(data.speed_ms, Math.sqrt(vx ** 2 + vy ** 2 + vz ** 2));
  const battery = formatNumber(data.battery?.percent ?? data.battery_percent);
  const heading = formatNumber(data.heading_deg ?? data.attitude?.yaw);
  const temperature = formatNumber(data.cpu_temp_c);
  const latency = formatNumber(data.latency_ms);

  const altEl = document.getElementById("altitude");
  const speedEl = document.getElementById("speed");
  const distEl = document.getElementById("distance");
  const batteryText = document.getElementById("batteryText");
  const batteryFill = document.getElementById("batteryFill");
  const headingEl = document.getElementById("heading");
  const temperatureEl = document.getElementById("temperature");
  const latencyEl = document.getElementById("latency");
  const modeText = document.getElementById("modeText");
  const signalText = document.getElementById("signalText");
  const slamText = document.getElementById("slamText");

  if (altEl) altEl.innerText = altitude.toFixed(1) + " m";
  if (speedEl) speedEl.innerText = speed.toFixed(1) + " m/s";
  if (distEl) distEl.innerText = Math.sqrt(vx ** 2 + vy ** 2).toFixed(1) + " m";
  if (headingEl) headingEl.innerText = heading.toFixed(0) + " deg";
  if (temperatureEl) temperatureEl.innerText = temperature ? temperature.toFixed(0) + " C" : "-- C";
  if (latencyEl) latencyEl.innerText = latency.toFixed(0) + " ms";
  if (modeText && data.flight_mode) modeText.innerText = String(data.flight_mode).toUpperCase();
  if (signalText) signalText.innerText = data.signal_strength_percent ? `${data.signal_strength_percent.toFixed(0)}%` : "Local";
  if (slamText) slamText.innerText = data.slam?.tracking ? "Active" : "Ready";
  if (batteryText) batteryText.innerText = battery.toFixed(0) + "%";

  if (batteryFill) {
    batteryFill.style.width = Math.max(0, Math.min(100, battery)) + "%";
    if (battery <= 15) {
      batteryFill.style.background = "red";
    } else if (battery <= 30) {
      batteryFill.style.background = "#eab308";
    } else {
      batteryFill.style.background = "#16a34a";
    }
  }
}

async function fetchConnectionStatus() {
  try {
    const response = await fetch(`${API_URL}/api/connection`);
    if (!response.ok) throw new Error('Connection status fetch failed');

    const data = await response.json();
    updateConnectionUI(Boolean(data.connected));
  } catch (error) {
    console.warn('Connection status unavailable:', error);
  }
}

async function toggleConnection() {
  if (!connectDroneBtn) return;

  updateConnectButton(isConnected, true);

  try {
    const endpoint = isConnected ? '/api/disconnect' : '/api/connect';
    const response = await fetch(`${API_URL}${endpoint}`, { method: 'POST' });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(getResponseMessage(error, 'Connection request failed'));
    }

    await fetchConnectionStatus();
    await fetchTelemetry();
  } catch (error) {
    console.error('Connection toggle error:', error);
    const message = error.message || 'Failed to change drone connection state';
    setConnectionError(message);
    showNotice(message + ". You can still plan LLM commands without hardware.", "error");
    updateConnectButton(isConnected);
  }
}

if (connectDroneBtn) {
  connectDroneBtn.addEventListener('click', toggleConnection);
}

async function fetchTelemetry() {
  try {
    const response = await fetch(`${API_URL}/api/telemetry`);
    if (!response.ok) throw new Error('Telemetry fetch failed');
    const data = await response.json();

    // Check if drone is actually connected
    if (data.connected === false) {
      updateConnectionUI(false);
      return;
    }

    // Update connection status
    updateConnectionUI(true);

    updateTelemetryUI(data);

  } catch (error) {
    console.warn('Backend not available:', error);
    updateConnectionUI(false);
  }
}

// Fetch telemetry every 1 second
setInterval(fetchTelemetry, 1000);
fetchTelemetry(); // Initial fetch
fetchConnectionStatus();

/* ================= WEBSOCKET FOR REAL-TIME UPDATES ================= */

function connectWebSocket() {
  try {
    const ws = new WebSocket(`${WS_URL}/ws/telemetry`);
    
    ws.onopen = () => {
      console.log('WebSocket connected');
      // Don't automatically mark as connected - wait for actual drone data
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === 'telemetry' || msg.type === 'telemetry_update') {
          // Check if drone is actually connected
          if (msg.data.connected === false) {
            updateConnectionUI(false);
            return;
          }

          // Update connection status
          updateConnectionUI(true);

          updateTelemetryUI(msg.data);
        }

        if (msg.type === 'connection_status' || msg.type === 'connection_change') {
          updateConnectionUI(Boolean(msg.data.connected));
        }

        if (msg.type === 'mission_update' && msg.data.mission_id === latestMission?.mission_id) {
          renderMission(msg.data);
        }

        if (msg.type === 'drone_link') {
          renderDroneLink(Boolean(msg.data.connected));
        }

        if (msg.type === 'vlm_observation') {
          renderObservation(msg.data);
        }

        if (msg.type === 'alert') {
          showNotice(`${msg.data.title}: ${msg.data.description}`, "error");
        }
      } catch (e) {
        console.warn('WebSocket message parse error:', e);
      }
    };

    ws.onerror = (error) => {
      console.warn('WebSocket error:', error);
      updateConnectionUI(false);
    };

    ws.onclose = () => {
      console.warn('WebSocket closed, reconnecting in 3s...');
      updateConnectionUI(false);
      setTimeout(connectWebSocket, 3000);
    };
  } catch (error) {
    console.warn('WebSocket connection failed:', error);
    updateConnectionUI(false);
    setTimeout(connectWebSocket, 3000);
  }
}

// Try to connect WebSocket
connectWebSocket();

/* ================= MISSION PLANNING (text -> Gemma 4 -> preview -> approve) ================= */

const sendBtn = document.getElementById("sendCommand");
const executeBtn = document.querySelector(".execute-btn");
const cancelBtn = document.querySelector(".cancel-btn");

const STATE_CLASS = {
  DRAFT: "ok", ACKED: "ok", READY: "ok", EXECUTING: "ok", COMPLETE: "ok",
  SENT: "warn", VALIDATING: "warn", REPLANNING: "warn", SAFE_HOLD: "warn", ACK_TIMEOUT: "warn",
  REJECTED: "bad", REJECTED_BY_DRONE: "bad", ABORTED: "bad", CANCELLED: "bad", EXPIRED: "bad",
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function describeStep(step) {
  const p = step.params || {};
  const n = (v, d = 0) => formatNumber(v, d).toFixed(1);
  switch (step.skill) {
    case "takeoff": return `Take off to ${n(p.altitude_m)} m`;
    case "move": return `Move forward ${n(p.dx_m)} m, left ${n(p.dy_m)} m, up ${n(p.dz_m)} m`;
    case "square": return `Fly a square, side ${n(p.side_m)} m`;
    case "circle": return `Fly a circle, radius ${n(p.radius_m)} m${p.laps ? `, ${p.laps} lap(s)` : ""}`;
    case "explore": return `Explore within ${n(p.radius_m)} m${p.target ? `, looking for "${p.target}"` : ""}${p.duration_s ? ` for ${p.duration_s} s` : ""}`;
    case "hold": return `Hover for ${n(p.duration_s)} s`;
    case "return": return "Return above the takeoff point";
    case "land": return "Land";
    default: return `${step.skill} ${JSON.stringify(p)}`;
  }
}

function setStateBadge(el, text, cls) {
  if (!el) return;
  el.textContent = text;
  el.className = `mission-state ${cls || ""}`;
}

function renderList(rows) {
  const commandList = document.getElementById("commandList");
  if (!commandList) return;
  commandList.innerHTML = rows.map((row, index) => `
    <div class="command-step ${row.error ? "step-error" : ""}">
      <div class="step-number">${row.marker ?? index + 1}</div>
      <div>${escapeHtml(row.text)}</div>
    </div>
  `).join("");
}

function renderMission(mission) {
  latestMission = mission;
  const rows = (mission.steps || []).map(step => ({ text: describeStep(step) }));
  (mission.success_criteria || []).forEach(c => rows.push({ marker: "✓", text: c }));
  (mission.errors || []).forEach(e => rows.push({ marker: "!", text: e, error: true }));
  renderList(rows);

  const last = (mission.history || []).slice(-1)[0];
  const label = `${mission.state.replace(/_/g, " ")}${last?.detail ? ` – ${last.detail}` : ""}`;
  setStateBadge(document.getElementById("missionState"), label, STATE_CLASS[mission.state]);
  if (executeBtn) executeBtn.disabled = mission.state !== "DRAFT";
}

function renderDroneLink(connected) {
  setStateBadge(document.getElementById("droneLinkState"), `Drone link: ${connected ? "online" : "offline"}`, connected ? "ok" : "bad");
}

function renderObservation(obs) {
  const el = document.getElementById("vlmObservation");
  if (!el || !obs) return;
  const parts = [
    obs.scene && `scene: ${obs.scene}`,
    obs.target_visible !== undefined && `target visible: ${obs.target_visible}`,
    obs.possible_route && `route: ${obs.possible_route}`,
    obs.suggested_next_step && `suggests: ${obs.suggested_next_step}`,
    obs.uncertainties?.length && `uncertain: ${obs.uncertainties.join(", ")}`,
  ].filter(Boolean);
  el.hidden = false;
  el.textContent = `VLM (advisory only) – ${parts.join(" · ")}`;
}

async function planMission(text) {
  const result = await window.Avinya.request("/api/missions/plan", {
    method: "POST",
    body: JSON.stringify({ text, context: clarificationContext }),
  });

  if (result.status === "needs_clarification") {
    clarificationContext = `${clarificationContext ? clarificationContext + "\n" : ""}Operator: ${text}\nPlanner asked: ${result.question}`;
    latestMission = null;
    renderList([{ marker: "?", text: result.question }]);
    setStateBadge(document.getElementById("missionState"), "Needs clarification – answer above", "warn");
    if (executeBtn) executeBtn.disabled = true;
    return;
  }

  clarificationContext = null;
  renderMission(result.mission);
  showNotice(result.status === "draft" ? "Mission planned. Review and approve." : "Mission failed validation.", result.status === "draft" ? "success" : "error");
}

if (sendBtn) {
  sendBtn.addEventListener("click", async () => {
    const input = document.getElementById("commandInput");
    const text = input.value.trim();
    if (!text) {
      showNotice("Please describe a task.", "info");
      return;
    }

    sendBtn.disabled = true;
    setStateBadge(document.getElementById("missionState"), "Planning with Gemma 4…", "warn");
    try {
      await planMission(text);
      input.value = "";
    } catch (error) {
      setStateBadge(document.getElementById("missionState"), "Planning failed", "bad");
      showNotice("Planning failed: " + error.message, "error");
    } finally {
      sendBtn.disabled = false;
    }
  });
}

if (executeBtn) {
  executeBtn.addEventListener("click", async () => {
    if (!latestMission || latestMission.state !== "DRAFT") {
      showNotice("Plan a valid mission first.", "info");
      return;
    }
    executeBtn.disabled = true;
    try {
      renderMission(await window.Avinya.request(`/api/missions/${latestMission.mission_id}/approve`, { method: "POST" }));
      showNotice("Mission signed and sent to drone.", "success");
    } catch (error) {
      executeBtn.disabled = false;
      showNotice("Send failed: " + error.message, "error");
    }
  });
}

if (cancelBtn) {
  cancelBtn.addEventListener("click", async () => {
    clarificationContext = null;
    if (!latestMission || ["COMPLETE", "ABORTED", "REJECTED", "REJECTED_BY_DRONE", "CANCELLED", "EXPIRED"].includes(latestMission.state)) {
      latestMission = null;
      renderList([]);
      setStateBadge(document.getElementById("missionState"), "No mission", "");
      return;
    }
    try {
      renderMission(await window.Avinya.request(`/api/missions/${latestMission.mission_id}/cancel`, { method: "POST" }));
      showNotice("Mission cancelled.", "info");
    } catch (error) {
      showNotice("Cancel failed: " + error.message, "error");
    }
  });
}

window.Avinya?.request("/api/drone/link")
  .then(link => {
    renderDroneLink(link.connected);
    renderObservation(link.last_observation);
  })
  .catch(() => renderDroneLink(false));

/* ================= QUICK ACTIONS ================= */

document.querySelectorAll(".quick-btn").forEach(btn => {
  btn.addEventListener("click", async () => {
    const label = btn.innerText.trim();
    if (/take ?off/i.test(label)) {
      document.getElementById("commandInput").value = "Take off to 1.5 m and hover";
      sendBtn?.click();
      return;
    }
    await window.Avinya.droneRequest(label);
  });
});
// Emergency stop is bound once in app-core.js (sends an abort request to the drone).

