const App = window.Avinya;

const statusFilter = document.getElementById('statusFilter');
const historyCard = document.querySelector('.history-card');
const historyCount = document.getElementById('historyCount');
const commandDetailsText = document.getElementById('commandDetailsText');

let historyEntries = [];

function statusClass(status) {
  const label = App.statusLabel(status);
  if (label === 'Completed') return 'completed';
  if (label === 'Failed' || label === 'Cancelled') return 'failed';
  return 'progress';
}

function statusIcon(status) {
  const label = App.statusLabel(status);
  if (label === 'Completed') return 'check-circle-2';
  if (label === 'Failed' || label === 'Cancelled') return 'x-circle';
  return 'clock-3';
}

function renderHistory() {
  if (!historyCard) return;

  const selected = statusFilter?.value || 'All';
  const filtered = historyEntries.filter((entry) => {
    return selected === 'All' || App.statusLabel(entry.status) === selected;
  });

  historyCard.querySelectorAll('.history-row').forEach(row => row.remove());
  const footer = historyCard.querySelector('.history-footer');

  if (!filtered.length) {
    const empty = document.createElement('div');
    empty.className = 'history-row';
    empty.dataset.status = 'None';
    empty.innerHTML = `
      <div class="history-time">--</div>
      <div class="history-command"><strong>No commands yet</strong><small>Send one from Dashboard</small></div>
      <div><span class="status-pill progress"><i data-lucide="clock-3"></i>Idle</span></div>
      <div class="history-exec">--</div>
      <div class="history-detail-action"></div>
    `;
    historyCard.insertBefore(empty, footer);
  }

  filtered.forEach((entry) => {
    const row = document.createElement('div');
    const label = App.statusLabel(entry.status);
    row.className = 'history-row';
    row.dataset.status = label;
    row.dataset.commandId = entry.command_id;
    row.innerHTML = `
      <div class="history-time">${App.formatDate(entry.timestamp)}</div>
      <div class="history-command">
        <strong>${entry.user_input || entry.command_type}</strong>
        <small>${String(entry.command_type || 'LLM AUTO').toUpperCase()} · ${(entry.ai_confidence * 100).toFixed(0)}%</small>
      </div>
      <div><span class="status-pill ${statusClass(entry.status)}"><i data-lucide="${statusIcon(entry.status)}"></i>${label}</span></div>
      <div class="history-exec">${entry.duration_sec ? `${entry.duration_sec.toFixed(2)} sec` : '--'}</div>
      <div class="history-detail-action">
        <button class="view-btn" type="button">View</button>
        <button class="chevron-btn" type="button" aria-label="Expand details"><i data-lucide="chevron-right"></i></button>
      </div>
    `;

    row.querySelector('.view-btn').addEventListener('click', () => {
      if (!commandDetailsText) return;
      commandDetailsText.textContent = `${entry.user_input || entry.command_type} | Status: ${label} | Result: ${entry.result_message || 'Queued'}`;
    });

    historyCard.insertBefore(row, footer);
  });

  if (historyCount) {
    historyCount.textContent = `Showing ${filtered.length ? 1 : 0} to ${filtered.length} of ${historyEntries.length} entries`;
  }

  if (window.lucide) lucide.createIcons();
}

async function loadHistory() {
  try {
    const data = await App.request('/api/command-history?limit=100');
    historyEntries = data.entries || [];
    renderHistory();
  } catch (error) {
    App.notify(`Unable to load command history: ${error.message}`, 'error');
  }
}

if (statusFilter) {
  statusFilter.addEventListener('change', renderHistory);
}

loadHistory();
setInterval(loadHistory, 5000);
