const App = window.Avinya;

const mapViewButtons = document.querySelectorAll('#mapViewSwitch button');
const mapCanvas = document.querySelector('.map-grid-bg');
const zoomLabel = document.querySelector('.map-zoom span');
const zoomIn = document.getElementById('zoomIn');
const zoomOut = document.getElementById('zoomOut');
let scale = 1;

mapViewButtons.forEach((button) => {
  button.addEventListener('click', () => {
    mapViewButtons.forEach((btn) => btn.classList.remove('active'));
    button.classList.add('active');
  });
});

function updateScale() {
  if (!mapCanvas) return;
  mapCanvas.style.setProperty('--map-scale', String(scale));
  if (zoomLabel) zoomLabel.textContent = `${Math.max(1, Math.round(5 / scale))} m`;
}

if (zoomIn) {
  zoomIn.addEventListener('click', () => {
    scale = Math.min(1.8, scale + 0.1);
    updateScale();
  });
}

if (zoomOut) {
  zoomOut.addEventListener('click', () => {
    scale = Math.max(0.8, scale - 0.1);
    updateScale();
  });
}

function placeMarker(selector, x, y) {
  const marker = document.querySelector(selector);
  if (!marker || !mapCanvas) return;
  marker.style.left = `${50 + Math.max(-40, Math.min(40, x * 4))}%`;
  marker.style.top = `${50 - Math.max(-40, Math.min(40, y * 4))}%`;
}

async function refreshMap() {
  try {
    const data = await App.request('/api/navigation/map');
    placeMarker('.drone-marker', data.drone_position?.x || 0, data.drone_position?.y || 0);

    const kpis = document.querySelectorAll('.map-kpi strong');
    if (kpis[0]) kpis[0].textContent = data.connected ? 'Live SLAM' : 'Offline Map';
    if (kpis[1]) kpis[1].textContent = data.slam?.tracking ? 'Tracking' : 'Standby';
    if (kpis[2]) kpis[2].textContent = `${Number(data.slam?.confidence || 0).toFixed(2)}`;
    if (kpis[3]) kpis[3].textContent = `${data.slam?.map_points || 0}`;
    if (kpis[4]) kpis[4].textContent = `${Number(data.heading_deg || 0).toFixed(0)} deg`;
    if (kpis[5]) kpis[5].textContent = `${(data.obstacles || []).length}`;
  } catch (error) {
    App.notify(`Map update failed: ${error.message}`, 'error');
  }
}

document.querySelectorAll('.tool-btn, .start-nav-btn, .save-map-btn').forEach((button) => {
  button.addEventListener('click', () => {
    App.notify(`${button.textContent.trim()} requested. Navigation backend endpoint is ready for integration.`, 'info');
  });
});

updateScale();
refreshMap();
setInterval(refreshMap, 2000);
