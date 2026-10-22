const App = window.Avinya;

const modeButtons = document.querySelectorAll('.mode-btn');
const presetButtons = document.querySelectorAll('#presetButtons button');
const speedSlider = document.getElementById('manualSpeedSlider');
const speedValue = document.getElementById('manualSpeedValue');

let speedScale = 0.5;
const controlSocket = App.createControlSocket({
  onMessage(message) {
    if (message.type === 'command_queued') {
      App.notify(`Command queued through WebSocket: ${message.data.type}`, 'success');
    }
    if (message.type === 'error') {
      App.notify(message.data?.message || 'WebSocket control error', 'error');
    }
  },
});

function updateSpeed(value) {
  speedScale = Number(value) / 100;
  if (speedValue) speedValue.textContent = `${value}%`;
}

async function queueCommand(commandText) {
  if (!/take ?off/i.test(commandText)) {
    await App.droneRequest(commandText);
    return;
  }

  // Takeoff is a mission: plan it, show it, and send only after operator approval.
  try {
    App.notify('Planning takeoff mission...', 'info');
    const result = await App.request('/api/missions/plan', {
      method: 'POST',
      body: JSON.stringify({ text: 'Take off to 1.5 m and hover' }),
    });
    if (result.status !== 'draft') {
      App.notify(result.question || (result.mission?.errors || []).join('; ') || 'Mission rejected', 'error');
      return;
    }
    const steps = result.mission.steps.map((s, i) => `${i + 1}. ${s.skill} ${JSON.stringify(s.params)}`).join('\n');
    if (!window.confirm(`Approve this mission?\n\n${steps}`)) return;
    await App.request(`/api/missions/${result.mission.mission_id}/approve`, { method: 'POST' });
    App.notify('Takeoff mission sent to drone.', 'success');
  } catch (error) {
    App.notify(`Takeoff failed: ${error.message}`, 'error');
  }
}

async function sendVelocity(vx, vy, vz) {
  try {
    if (controlSocket.send({ type: 'velocity', vx, vy, vz, priority: 10 })) {
      return;
    }

    await App.request('/api/manual/velocity', {
      method: 'POST',
      body: JSON.stringify({ vx, vy, vz }),
    });
    App.notify('Manual velocity command queued.', 'success');
  } catch (error) {
    App.notify(`Manual velocity failed: ${error.message}`, 'error');
  }
}

modeButtons.forEach((button) => {
  button.addEventListener('click', () => {
    modeButtons.forEach((btn) => btn.classList.remove('active'));
    button.classList.add('active');
  });
});

presetButtons.forEach((button) => {
  button.addEventListener('click', () => {
    presetButtons.forEach((btn) => btn.classList.remove('active'));
    button.classList.add('active');

    if (speedSlider) {
      const numericValue = parseInt(button.textContent, 10);
      speedSlider.value = numericValue;
      updateSpeed(numericValue);
    }
  });
});

if (speedSlider) {
  speedSlider.addEventListener('input', () => updateSpeed(speedSlider.value));
  updateSpeed(speedSlider.value);
}

document.querySelectorAll('.manual-quick-btn').forEach((button) => {
  button.addEventListener('click', () => queueCommand(button.textContent.trim()));
});

const movementMap = new Map([
  ['Forward', [1, 0, 0]],
  ['Backward', [-1, 0, 0]],
  ['Left', [0, -1, 0]],
  ['Right', [0, 1, 0]],
]);

document.querySelectorAll('.movement-grid button').forEach((button) => {
  button.addEventListener('click', () => {
    const label = button.textContent.trim();
    const vector = movementMap.get(label);
    if (!vector) return;
    sendVelocity(vector[0] * speedScale, vector[1] * speedScale, vector[2] * speedScale);
  });
});

document.querySelectorAll('.ring-arrow').forEach((button) => {
  button.addEventListener('click', () => {
    if (button.classList.contains('ring-up')) sendVelocity(speedScale, 0, 0);
    if (button.classList.contains('ring-down')) sendVelocity(-speedScale, 0, 0);
    if (button.classList.contains('ring-left')) sendVelocity(0, -speedScale, 0);
    if (button.classList.contains('ring-right')) sendVelocity(0, speedScale, 0);
  });
});

const disarmBtn = document.querySelector('.disarm-btn');
if (disarmBtn) {
  disarmBtn.addEventListener('click', () => queueCommand('disarm'));
}

async function refreshManualTelemetry() {
  try {
    const telemetry = await App.request('/api/telemetry');
    const values = document.querySelectorAll('.metric-box strong');
    if (values[0]) values[0].textContent = `${Number(telemetry.position?.z || 0).toFixed(1)} m`;
    if (values[1]) values[1].textContent = `${Number(telemetry.velocity?.x || 0).toFixed(1)} m/s`;
    if (values[2]) values[2].textContent = telemetry.armed ? 'Armed' : 'Disarmed';
    if (values[3]) values[3].textContent = telemetry.flight_mode || 'unknown';
  } catch (error) {
    // The shared shell already shows backend state.
  }
}

refreshManualTelemetry();
setInterval(refreshManualTelemetry, 1000);
