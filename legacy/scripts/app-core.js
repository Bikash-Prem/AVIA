(function () {
  const API_BASE_URL = window.location.origin && window.location.origin !== 'null'
    ? window.location.origin
    : 'http://127.0.0.1:8000';

  const App = {
    apiBaseUrl: API_BASE_URL,
    wsBaseUrl: API_BASE_URL.replace(/^http/, 'ws'),

    async request(path, options = {}) {
      const response = await fetch(`${API_BASE_URL}${path}`, {
        headers: {
          'Content-Type': 'application/json',
          ...(options.headers || {}),
        },
        ...options,
      });

      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || data.message || `Request failed: ${response.status}`);
      }

      return data;
    },

    notify(message, type = 'info') {
      let notice = document.getElementById('appNotice');
      if (!notice) {
        notice = document.createElement('div');
        notice.id = 'appNotice';
        notice.className = 'dashboard-notice';
        const main = document.querySelector('.main') || document.body;
        main.prepend(notice);
      }

      notice.textContent = message;
      notice.className = `dashboard-notice ${type}`;
      clearTimeout(App._noticeTimer);
      requestAnimationFrame(() => notice.classList.add('show'));
      App._noticeTimer = setTimeout(() => notice.classList.remove('show'), 4200);
    },

    formatDate(value) {
      const date = value ? new Date(value) : new Date();
      if (Number.isNaN(date.getTime())) return '--';
      return date.toLocaleDateString([], { month: 'short', day: '2-digit', year: 'numeric' })
        + '<br>'
        + date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    },

    statusLabel(status) {
      const normalized = String(status || 'unknown').toLowerCase();
      if (normalized === 'completed') return 'Completed';
      if (normalized === 'executing' || normalized === 'validating' || normalized === 'queued') return 'In Progress';
      if (normalized === 'failed') return 'Failed';
      if (normalized === 'cancelled') return 'Cancelled';
      return normalized.replace(/\b\w/g, char => char.toUpperCase());
    },

    createControlSocket({ onMessage, onOpen, onClose } = {}) {
      let socket = null;
      let isOpen = false;

      const connect = () => {
        try {
          socket = new WebSocket(`${App.wsBaseUrl}/ws/control`);
          socket.onopen = () => {
            isOpen = true;
            if (onOpen) onOpen();
          };
          socket.onmessage = (event) => {
            const message = JSON.parse(event.data);
            if (onMessage) onMessage(message);
          };
          socket.onclose = () => {
            isOpen = false;
            if (onClose) onClose();
            setTimeout(connect, 2000);
          };
          socket.onerror = () => {
            isOpen = false;
          };
        } catch (error) {
          isOpen = false;
          setTimeout(connect, 2000);
        }
      };

      connect();

      return {
        send(payload) {
          if (!isOpen || !socket || socket.readyState !== WebSocket.OPEN) {
            return false;
          }

          socket.send(JSON.stringify(payload));
          return true;
        },
        isOpen() {
          return isOpen;
        },
      };
    },

    // The ground station only asks the onboard executor to hold/return/land/abort;
    // anything that flies a path must go through a planned, approved mission.
    async droneRequest(label) {
      const action = { land: 'land', hover: 'hold', hold: 'hold', 'return home': 'return' }[label.trim().toLowerCase()];
      if (!action) {
        App.notify(`${label} is handled onboard; use Land, Hover, Return Home or Emergency Stop.`, 'error');
        return;
      }
      try {
        await App.request('/api/drone/request', { method: 'POST', body: JSON.stringify({ action }) });
        App.notify(`${label} request sent to drone.`, 'success');
      } catch (error) {
        App.notify(`${label} failed: ${error.message}`, 'error');
      }
    },

    initShell() {
      if (window.lucide) lucide.createIcons();

      const settingsToggle = document.getElementById('settingsToggle');
      const settingsSubmenu = document.getElementById('settingsSubmenu');
      if (settingsToggle && settingsSubmenu && !settingsToggle.dataset.bound) {
        settingsToggle.dataset.bound = 'true';
        settingsToggle.addEventListener('click', () => {
          settingsToggle.classList.toggle('open');
          settingsSubmenu.classList.toggle('open');
        });
      }

      document.querySelectorAll('.emergency-btn').forEach((button) => {
        if (button.dataset.bound) return;
        button.dataset.bound = 'true';
        button.addEventListener('click', async () => {
          try {
            await App.request('/api/emergency-stop', { method: 'POST' });
            App.notify('Emergency stop sent.', 'error');
          } catch (error) {
            App.notify(`Emergency stop failed: ${error.message}`, 'error');
          }
        });
      });

      App.refreshConnectionSummary();
      setInterval(App.refreshConnectionSummary, 3000);
    },

    async refreshConnectionSummary() {
      try {
        const [connection, telemetry] = await Promise.all([
          App.request('/api/connection'),
          App.request('/api/telemetry'),
        ]);

        const statusLines = document.querySelectorAll('.status-line');
        const latencyEls = document.querySelectorAll('#latency');
        const connected = Boolean(connection.connected);

        statusLines.forEach((line) => {
          if (line.id === 'connectionStatusLine') return;
          line.style.color = connected ? '#16a34a' : '#dc2626';
          line.innerHTML = `<span>●</span>${connected ? 'Connected' : 'Disconnected'}`;
        });

        latencyEls.forEach((el) => {
          el.textContent = `${Number(telemetry.latency_ms || 0).toFixed(0)} ms`;
        });
      } catch (error) {
        document.querySelectorAll('.status-line').forEach((line) => {
          if (line.id === 'connectionStatusLine') return;
          line.style.color = '#dc2626';
          line.innerHTML = '<span>●</span>Backend Offline';
        });
      }
    },
  };

  window.Avinya = App;
  document.addEventListener('DOMContentLoaded', () => App.initShell());
}());
