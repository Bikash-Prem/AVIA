lucide.createIcons();

// small interactions for the About page

/* ================= SETTINGS DROPDOWN ================= */

const settingsToggle = document.getElementById('settingsToggle');
const settingsSubmenu = document.getElementById('settingsSubmenu');

if (settingsToggle && settingsSubmenu) {
  settingsToggle.addEventListener('click', () => {
    settingsToggle.classList.toggle('open');
    settingsSubmenu.classList.toggle('open');
  });
}

// small interactions for the About page
document.addEventListener('DOMContentLoaded', () => {
  const verEl = document.getElementById('appVersion');
  if (verEl) {
    verEl.addEventListener('click', () => {
      navigator.clipboard && navigator.clipboard.writeText(verEl.innerText);
      verEl.style.opacity = 0.7;
      setTimeout(() => verEl.style.opacity = 1, 300);
    });
  }
});
