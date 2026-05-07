lucide.createIcons();

const settingsToggle = document.getElementById('settingsToggle');
const settingsSubmenu = document.getElementById('settingsSubmenu');

if (settingsToggle && settingsSubmenu) {
  settingsToggle.addEventListener('click', () => {
    settingsToggle.classList.toggle('open');
    settingsSubmenu.classList.toggle('open');
  });
}

const submenuItems = document.querySelectorAll('.nav-submenu-item');
const currentPage = window.location.pathname.split('/').pop() || 'settings.html';

submenuItems.forEach(item => {
  const href = item.getAttribute('href') || '';
  const fileName = href.split('/').pop().split('?')[0];
  if (fileName === currentPage) {
    item.classList.add('active');
  }
});

if (settingsToggle && settingsSubmenu && (currentPage.startsWith('settings-') || currentPage === 'settings.html')) {
  settingsToggle.classList.add('active', 'open');
  settingsSubmenu.classList.add('open');
}

const sliders = document.querySelectorAll('input[type="range"]');

function formatSliderValue(slider) {
  const valueSpan = slider.nextElementSibling;
  if (!valueSpan || !valueSpan.classList.contains('value')) {
    return;
  }

  let displayValue = slider.value;

  if (slider.max === '2') {
    displayValue = Number(displayValue).toFixed(1);
  } else if (slider.parentElement.textContent.includes('%')) {
    displayValue += ' %';
  } else if (slider.parentElement.textContent.includes('m/s')) {
    displayValue += ' m/s';
  } else if (slider.parentElement.textContent.includes('min')) {
    displayValue += ' min';
  } else if (slider.parentElement.textContent.includes('sec')) {
    displayValue += ' sec';
  } else if (slider.parentElement.textContent.includes('°')) {
    displayValue += ' °';
  } else if (slider.parentElement.textContent.includes('m')) {
    displayValue += ' m';
  }

  valueSpan.textContent = displayValue;
}

sliders.forEach(slider => {
  slider.addEventListener('input', () => formatSliderValue(slider));
  formatSliderValue(slider);
});

const restoreBtn = document.getElementById('restoreDefaults');
if (restoreBtn) {
  restoreBtn.addEventListener('click', () => {
    if (!confirm('Are you sure you want to restore all settings to defaults?')) {
      return;
    }

    document.querySelectorAll('input, select, textarea').forEach(input => {
      if (input.tagName === 'INPUT' && input.type === 'checkbox') {
        input.checked = input.defaultChecked;
        return;
      }

      if (input.tagName === 'INPUT' && input.type === 'range') {
        input.value = input.defaultValue;
        formatSliderValue(input);
        return;
      }

      if (!input.readOnly) {
        input.value = input.defaultValue;
      }
    });

    alert('Settings restored to defaults!');
  });
}

const saveBtn = document.querySelector('.btn-primary');
if (saveBtn) {
  saveBtn.addEventListener('click', () => {
    alert('Settings saved successfully!');
  });
}

const cancelBtn = document.querySelector('.btn-secondary');
if (cancelBtn && cancelBtn.textContent.includes('Cancel')) {
  cancelBtn.addEventListener('click', () => window.history.back());
}
