const App = window.Avinya;

async function refreshSafety() {
  try {
    const [status, safety] = await Promise.all([
      App.request('/api/status'),
      App.request('/api/safety/status'),
    ]);

    const kpis = document.querySelectorAll('.safety-kpi strong');
    if (kpis[0]) kpis[0].textContent = safety.safety_enabled ? 'Enabled' : 'Disabled';
    if (kpis[1]) kpis[1].textContent = safety.battery_safe ? 'Safe' : 'Critical';
    if (kpis[2]) kpis[2].textContent = safety.slam_tracking_ok ? 'Ready' : 'Standby';
    if (kpis[3]) kpis[3].textContent = safety.collision_avoidance_active ? 'Active' : 'Off';
    if (kpis[4]) kpis[4].textContent = status.connected ? 'Connected' : 'Disconnected';
    if (kpis[5]) kpis[5].textContent = safety.failsafe_status || 'idle';

    document.querySelectorAll('.safety-list-row').forEach((row) => {
      const text = row.textContent.toLowerCase();
      const state = row.querySelector('strong');
      if (!state) return;
      if (text.includes('battery')) state.textContent = safety.battery_safe ? 'Ready' : 'Critical';
      if (text.includes('slam')) state.textContent = safety.slam_tracking_ok ? 'Ready' : 'Standby';
      if (text.includes('collision')) state.textContent = safety.collision_avoidance_active ? 'Ready' : 'Off';
    });
  } catch (error) {
    App.notify(`Safety status unavailable: ${error.message}`, 'error');
  }
}

document.querySelectorAll('.protocol-item, .outline-btn, .export-btn').forEach((button) => {
  button.addEventListener('click', () => {
    App.notify(`${button.textContent.trim()} opened.`, 'info');
  });
});

refreshSafety();
setInterval(refreshSafety, 2000);
