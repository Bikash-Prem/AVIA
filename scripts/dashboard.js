lucide.createIcons();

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

/* ================= MOCK LIVE TELEMETRY ================= */

setInterval(() => {

  const altitude = (1 + Math.random() * 3).toFixed(1);
  const speed = (1 + Math.random() * 2).toFixed(1);
  const distance = (Math.random() * 10).toFixed(1);
  const temp = (40 + Math.random() * 6).toFixed(0);

  const altEl = document.getElementById("altitude");
  const speedEl = document.getElementById("speed");
  const distEl = document.getElementById("distance");
  const tempEl = document.getElementById("temperature");

  if (altEl) altEl.innerText = altitude + " m";
  if (speedEl) speedEl.innerText = speed + " m/s";
  if (distEl) distEl.innerText = distance + " m";
  if (tempEl) tempEl.innerText = temp + " °C";

}, 2500);

/* ================= BATTERY SIMULATION ================= */

let battery = 78;

setInterval(() => {

  battery--;

  const fill = document.getElementById("batteryFill");
  const text = document.getElementById("batteryText");

  if (fill && text) {

    if (battery <= 15) {
      fill.style.background = "red";
    }

    if (battery <= 0) {
      battery = 100;
      fill.style.background = "#16a34a";
    }

    text.innerText = battery + "%";
    fill.style.width = battery + "%";
  }

}, 5000);

/* ================= SEND COMMAND ================= */

const sendBtn = document.getElementById("sendCommand");

if (sendBtn) {
  sendBtn.addEventListener("click", () => {

    const command = document.getElementById("commandInput").value;

    if (!command.trim()) {
      alert("Please enter a command.");
      return;
    }

    console.log("Sending command to backend:", command);

    /*
      BACKEND API EXAMPLE:

      fetch('/api/send-command', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          command
        })
      })

    */

    alert("Command sent successfully!");

  });
}

/* ================= QUICK ACTIONS ================= */

const quickButtons = document.querySelectorAll(".quick-btn");

quickButtons.forEach(btn => {

  btn.addEventListener("click", () => {

    const action = btn.innerText.trim();

    console.log("Quick action:", action);

    /*
      BACKEND API CALL HERE
    */

    alert(action + " command triggered");

  });

});
