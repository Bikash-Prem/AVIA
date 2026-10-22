const App = window.Avinya;

const submenuItems = document.querySelectorAll('.nav-submenu-item');
const currentPage = window.location.pathname.split('/').pop() || 'settings.html';
const settingsToggle = document.getElementById('settingsToggle');
const settingsSubmenu = document.getElementById('settingsSubmenu');

function currentSection() {
  if (currentPage.includes('ai-llm')) return 'ai-llm';
  if (currentPage.startsWith('settings-')) return currentPage.replace('settings-', '').replace('.html', '');
  return 'general';
}

submenuItems.forEach(item => {
  const href = item.getAttribute('href') || '';
  const fileName = href.split('/').pop().split('?')[0];
  if (fileName === currentPage) item.classList.add('active');
});

if (settingsToggle && settingsSubmenu && (currentPage.startsWith('settings-') || currentPage === 'settings.html')) {
  settingsToggle.classList.add('active', 'open');
  settingsSubmenu.classList.add('open');
}

const sliders = document.querySelectorAll('input[type="range"]');

function formatSliderValue(slider) {
  const valueSpan = slider.nextElementSibling;
  if (!valueSpan || !valueSpan.classList.contains('value')) return;

  let displayValue = slider.value;
  const context = slider.parentElement.textContent;
  if (slider.max === '2') displayValue = Number(displayValue).toFixed(1);
  else if (context.includes('%')) displayValue += ' %';
  else if (context.includes('m/s')) displayValue += ' m/s';
  else if (context.includes('min')) displayValue += ' min';
  else if (context.includes('sec')) displayValue += ' sec';
  else if (context.includes('°')) displayValue += ' °';
  else if (context.includes('m')) displayValue += ' m';

  valueSpan.textContent = displayValue;
}

function collectSettings() {
  const payload = {};
  document.querySelectorAll('.settings-group').forEach((group, index) => {
    const label = group.querySelector('label')?.textContent?.trim() || `field_${index}`;
    const key = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    const input = group.querySelector('input, select, textarea');
    if (!input) return;

    if (input.type === 'checkbox') payload[key] = input.checked;
    else if (input.type === 'number' || input.type === 'range') payload[key] = Number(input.value);
    else payload[key] = input.value;
  });
  return payload;
}

function applySettings(settings) {
  if (!settings) return;
  document.querySelectorAll('.settings-group').forEach((group, index) => {
    const label = group.querySelector('label')?.textContent?.trim() || `field_${index}`;
    const key = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    if (!(key in settings)) return;
    const input = group.querySelector('input, select, textarea');
    if (!input) return;

    if (input.type === 'checkbox') input.checked = Boolean(settings[key]);
    else input.value = settings[key];
    if (input.type === 'range') formatSliderValue(input);
  });
}

async function loadSettings() {
  try {
    const section = currentSection();
    const data = await App.request(`/api/settings/${section}`);
    const localData = JSON.parse(localStorage.getItem(`avinya-settings-${section}`) || '{}');
    applySettings({ ...data, ...localData });
  } catch (error) {
    const section = currentSection();
    const localData = JSON.parse(localStorage.getItem(`avinya-settings-${section}`) || '{}');
    applySettings(localData);
  }
}

sliders.forEach(slider => {
  slider.addEventListener('input', () => formatSliderValue(slider));
  formatSliderValue(slider);
});

const restoreBtn = document.getElementById('restoreDefaults');
if (restoreBtn) {
  restoreBtn.addEventListener('click', () => {
    document.querySelectorAll('input, select, textarea').forEach(input => {
      if (input.tagName === 'INPUT' && input.type === 'checkbox') input.checked = input.defaultChecked;
      else if (input.tagName === 'INPUT' && input.type === 'range') {
        input.value = input.defaultValue;
        formatSliderValue(input);
      } else if (!input.readOnly) {
        input.value = input.defaultValue;
      }
    });
    App.notify('Settings restored to defaults.', 'info');
  });
}

const saveBtn = document.querySelector('.btn-primary');
if (saveBtn) {
  saveBtn.addEventListener('click', async () => {
    const section = currentSection();
    const payload = collectSettings();
    localStorage.setItem(`avinya-settings-${section}`, JSON.stringify(payload));

    try {
      await App.request(`/api/settings/${section}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
      App.notify('Settings saved to backend.', 'success');
    } catch (error) {
      App.notify('Backend unavailable. Settings saved locally.', 'info');
    }
  });
}

const cancelBtn = document.querySelector('.btn-secondary');
if (cancelBtn && cancelBtn.textContent.includes('Cancel')) {
  cancelBtn.addEventListener('click', () => window.history.back());
}

loadSettings();
