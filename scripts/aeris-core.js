/* AERIS AI shared shell: navigation, top status bar, API client, live events, dialogs. */
(function () {
  const ORIGIN = location.origin && location.origin !== "null" ? location.origin : "http://127.0.0.1:8000";
  const NAV = [
    ["Operate", [["dashboard.html", "layout-dashboard", "Mission Control"], ["flight.html", "plane", "Flight"]]],
    ["See", [["perception.html", "scan-eye", "Camera & VLM"], ["mapping.html", "map", "Map"], ["detections.html", "crosshair", "Detections"]]],
    ["Review", [["agent.html", "bot", "Mission & Skills"], ["logs.html", "scroll-text", "Flight Logs"]]],
    ["System", [["config.html", "settings", "System Configuration"]]],
  ];
  const FLAT_NAV = NAV.flatMap(([, items]) => items);
  const BRAND_MARK = `<svg class="brand-mark" viewBox="0 0 40 40" fill="none" aria-hidden="true">
    <path d="M20 2 L37 11.5 V28.5 L20 38 L3 28.5 V11.5 Z" stroke="#00D5FF" stroke-width="1.5" fill="rgba(0,213,255,.06)"/>
    <path d="M11 26 L20 11 L29 26" stroke="#E6F0FA" stroke-width="2.2" stroke-linejoin="round"/>
    <path d="M14.5 21.5 H25.5" stroke="#FFB020" stroke-width="2.2"/>
    <circle cx="20" cy="29.5" r="1.8" fill="#00D5FF"/></svg>`;
  const STATE_CLASS = {
    IDLE: "s-off", DRAFT: "s-sim", SENT: "s-warn", ACKED: "s-ok", VALIDATING: "s-warn", READY: "s-ok",
    EXECUTING: "s-ok", REPLANNING: "s-warn", SAFE_HOLD: "s-warn", COMPLETE: "s-ok", ABORTED: "s-bad",
    REJECTED: "s-bad", REJECTED_BY_DRONE: "s-bad", CANCELLED: "s-off", ACK_TIMEOUT: "s-bad", EXPIRED: "s-off",
    ok: "s-ok", degraded: "s-warn", failed: "s-bad", unknown: "s-off",
  };
  const listeners = {};
  let socket = null;

  const A = {
    origin: ORIGIN,
    status: null,
    NAV: FLAT_NAV,

    esc(v) {
      return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    },
    num(v, d = 1, fallback = "--") {
      const n = Number(v);
      return Number.isFinite(n) ? n.toFixed(d) : fallback;
    },
    dur(s) {
      const n = Math.max(0, Math.round(Number(s) || 0));
      const h = Math.floor(n / 3600), m = Math.floor((n % 3600) / 60), sec = n % 60;
      return (h ? `${h}:` : "") + `${String(m).padStart(h ? 2 : 1, "0")}:${String(sec).padStart(2, "0")}`;
    },
    time(iso) {
      if (!iso) return "--";
      const d = new Date(iso);
      return Number.isNaN(d.getTime()) ? "--" : d.toLocaleTimeString([], { hour12: false });
    },
    stateClass(state) { return STATE_CLASS[state] || "s-off"; },
    human(s) { return String(s ?? "").replace(/_/g, " ").toLowerCase().replace(/^\w/, c => c.toUpperCase()); },
    sourceTag(source) {
      if (source === "sitl") return '<span class="tag sim" title="Data from PX4 SITL + Gazebo">Gazebo SITL</span>';
      if (source === "hardware") return '<span class="tag live" title="Data from the real drone">Live drone</span>';
      if (source === "ground") return '<span class="tag muted">Ground station</span>';
      return '<span class="tag muted" title="Vehicle has not identified itself yet">Unknown source</span>';
    },
    icons() { if (window.lucide) lucide.createIcons(); },

    // ---------------- auth
    token() { try { return sessionStorage.getItem("aeris.token") || ""; } catch { return ""; } },
    setToken(t) { try { t ? sessionStorage.setItem("aeris.token", t) : sessionStorage.removeItem("aeris.token"); } catch { /* private mode */ } A.renderUser(); },

    async api(path, { method = "GET", body, raw = false, retry = true } = {}) {
      const headers = { "Content-Type": "application/json" };
      if (A.token()) headers.Authorization = `Bearer ${A.token()}`;
      let res;
      try {
        res = await fetch(ORIGIN + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
      } catch (e) {
        throw new Error("Backend unreachable");
      }
      if (res.status === 401 && retry && method !== "GET") {
        const ok = await A.signIn("This action needs operator sign-in.");
        if (ok) return A.api(path, { method, body, raw, retry: false });
      }
      if (raw) return res;
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = Array.isArray(data.detail) ? data.detail.map(d => d.msg).join("; ") : data.detail;
        throw new Error(detail || `Request failed (${res.status})`);
      }
      return data;
    },

    async signIn(reason = "") {
      const m = A.modal(`
        <h2>Operator sign-in</h2>
        <p class="muted small">${A.esc(reason)} Privileged actions (approve, cancel, flight actions, candidate approval)
          require the operator token configured as <code>OPERATOR_TOKEN</code> in <code>backend/.env</code>.</p>
        <label class="field">Operator token<input type="password" id="tokIn" autocomplete="current-password"></label>
        <p class="small" id="tokErr" style="color:var(--red)"></p>
        <div class="actions"><button class="btn ghost" data-x>Cancel</button><button class="btn primary" id="tokGo">Sign in</button></div>`);
      return new Promise(resolve => {
        const input = m.el.querySelector("#tokIn");
        input.focus();
        const go = async () => {
          try {
            await fetch(ORIGIN + "/api/auth/check", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: input.value }) })
              .then(async r => { if (!r.ok) throw new Error((await r.json()).detail || "Invalid token"); });
            A.setToken(input.value);
            m.close();
            A.toast("Signed in as operator", "success");
            resolve(true);
          } catch (e) {
            m.el.querySelector("#tokErr").textContent = e.message;
          }
        };
        m.el.querySelector("#tokGo").onclick = go;
        input.onkeydown = e => { if (e.key === "Enter") go(); };
        m.onclose = () => resolve(false);
      });
    },

    // ---------------- live events
    on(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    connect() {
      try {
        socket = new WebSocket(ORIGIN.replace(/^http/, "ws") + "/ws/events");
        socket.onmessage = ev => {
          let msg;
          try { msg = JSON.parse(ev.data); } catch { return; }
          (listeners[msg.type] || []).forEach(fn => fn(msg.data));
          (listeners["*"] || []).forEach(fn => fn(msg));
        };
        socket.onopen = () => (listeners.__open || []).forEach(fn => fn());
        socket.onclose = () => { (listeners.__close || []).forEach(fn => fn()); setTimeout(A.connect, 2500); };
      } catch {
        setTimeout(A.connect, 2500);
      }
    },

    // ---------------- UI primitives
    toast(message, type = "info") {
      const box = document.getElementById("toasts");
      if (!box) return;
      const t = document.createElement("div");
      t.className = `toast ${type}`;
      t.setAttribute("role", type === "error" ? "alert" : "status");
      t.textContent = message;
      box.appendChild(t);
      setTimeout(() => t.remove(), type === "error" ? 7000 : 4200);
    },
    modal(html, { wide = false } = {}) {
      const back = document.createElement("div");
      back.className = "modal-back";
      back.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">${html}</div>`;
      document.body.appendChild(back);
      const api = {
        el: back.querySelector(".modal"),
        onclose: null,
        close() { back.remove(); document.removeEventListener("keydown", esc); if (api.onclose) api.onclose(); },
      };
      const esc = e => { if (e.key === "Escape") api.close(); };
      document.addEventListener("keydown", esc);
      back.addEventListener("click", e => { if (e.target === back || e.target.closest("[data-x]")) api.close(); });
      A.icons();
      return api;
    },
    confirm({ title, body, confirm = "Confirm", danger = false }) {
      const m = A.modal(`<h2>${A.esc(title)}</h2><div class="muted">${body}</div>
        <div class="actions"><button class="btn ghost" data-x>Cancel</button>
        <button class="btn ${danger ? "danger" : "primary"}" id="cfmGo">${A.esc(confirm)}</button></div>`);
      m.el.querySelector("#cfmGo").focus();
      return new Promise(resolve => {
        let done = false;
        m.el.querySelector("#cfmGo").onclick = () => { done = true; m.close(); resolve(true); };
        m.onclose = () => { if (!done) resolve(false); };
      });
    },
    async act(button, fn, okMsg) {
      if (button) button.disabled = true;
      try {
        const r = await fn();
        if (okMsg) A.toast(okMsg, "success");
        return r;
      } catch (e) {
        A.toast(e.message, "error");
        return null;
      } finally {
        if (button) button.disabled = false;
      }
    },
    empty(text) { return `<div class="empty">${A.esc(text)}</div>`; },

    // ---------------- shell
    renderShell() {
      const page = location.pathname.split("/").pop() || "dashboard.html";
      const sidebar = document.getElementById("sidebar");
      sidebar.innerHTML = `
        <a class="brand" href="index.html" style="text-decoration:none" aria-label="AERIS home">${BRAND_MARK}
          <div><div class="brand-name">AERIS</div><div class="brand-sub">Mission control</div></div></a>
        <nav aria-label="Main">${NAV.map(([group, items]) => `<div class="nav-group">${group}</div>${items.map(([href, icon, label]) => `
          <a class="nav-item ${href === page ? "active" : ""}" href="${href}" ${href === page ? 'aria-current="page"' : ""}>
            <i data-lucide="${icon}"></i>${label}</a>`).join("")}`).join("")}
        </nav>
        <div class="sidebar-foot"><b>Ground LLM</b> Gemma 4 (Ollama)<br>Missions run on the connected vehicle</div>`;
      const title = FLAT_NAV.find(n => n[0] === page)?.[2] || document.title;
      document.getElementById("topbar").innerHTML = `
        <button class="btn sm ghost menu-btn" id="menuBtn" aria-label="Open navigation"><i data-lucide="menu"></i></button>
        <div class="page-title">${A.esc(title)}</div>
        <span class="clock hide-sm" id="tbClock" aria-label="UTC time">--:--:-- UTC</span>
        <span class="chip hide-sm" id="tbBackend"><span class="dot"></span>Backend</span>
        <span class="chip" id="tbLink"><span class="dot"></span>Vehicle</span>
        <span class="chip" id="tbMission"><span class="dot"></span>Mission: --</span>
        <button class="btn sm" id="tbUser"><i data-lucide="user-round"></i><span>Operator</span></button>`;
      document.getElementById("menuBtn").onclick = () => document.body.classList.toggle("nav-open");
      document.getElementById("tbUser").onclick = () => {
        if (A.token()) {
          A.confirm({ title: "Sign out?", body: "Privileged actions will ask for the operator token again." })
            .then(ok => { if (ok) { A.setToken(""); A.toast("Signed out"); } });
        } else {
          A.signIn();
        }
      };
      A.renderUser();
      A.icons();
    },
    /** GSAP layer: one entrance sequence per page, a curtain between pages, and pulses when live numbers change. */
    motion() {
      const g = window.gsap;
      const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (!g || calm) return;
      const curtain = document.createElement("div");
      curtain.className = "curtain";
      document.body.appendChild(curtain);
      g.set(curtain, { scaleY: 1, transformOrigin: "top" });
      const tl = g.timeline({ defaults: { ease: "power3.out" } });
      tl.to(curtain, { scaleY: 0, duration: 0.55, ease: "power4.inOut" })
        .from(".sidebar .nav-item", { x: -14, opacity: 0, stagger: 0.035, duration: 0.4 }, "-=0.25")
        .from(".topbar .page-title", { y: 10, opacity: 0, duration: 0.45 }, "<")
        .from(".content > *", { y: 14, opacity: 0, duration: 0.5, stagger: 0.06, clearProps: "all" }, "-=0.35");
      document.addEventListener("click", e => {
        const a = e.target.closest("a.nav-item, a.brand");
        if (!a || a.target || e.metaKey || e.ctrlKey || a.getAttribute("href") === location.pathname.split("/").pop()) return;
        e.preventDefault();
        g.set(curtain, { transformOrigin: "bottom" });
        g.to(curtain, { scaleY: 1, duration: 0.32, ease: "power3.in", onComplete: () => { location.href = a.href; } });
      });
      // Live numbers: when a stat changes, nudge it so the eye finds what moved.
      const seen = new WeakMap();
      new MutationObserver(muts => {
        for (const m of muts) {
          const el = m.target.nodeType === 3 ? m.target.parentElement : m.target;
          const stat = el?.closest?.(".stat .value");
          if (!stat || seen.get(stat) === stat.textContent) continue;
          const first = !seen.has(stat);
          seen.set(stat, stat.textContent);
          if (!first) g.fromTo(stat, { color: "#FF7A1A", y: -3 }, { color: "", y: 0, duration: 0.9, ease: "power2.out", clearProps: "color,transform" });
        }
      }).observe(document.querySelector(".content"), { subtree: true, childList: true, characterData: true });
    },
    renderUser() {
      const b = document.getElementById("tbUser");
      if (b) b.querySelector("span").textContent = A.token() ? "Operator (signed in)" : "Sign in";
    },
    setChip(id, cls, text, title = "") {
      const el = document.getElementById(id);
      if (!el) return;
      el.className = `chip ${cls}`;
      el.innerHTML = `<span class="dot"></span>${A.esc(text)}`;
      el.title = title;
    },
    async refreshStatus() {
      try {
        const s = await A.api("/api/system/status");
        A.status = s;
        A.setChip("tbBackend", "s-ok", "Backend online");
        if (s.link.connected) {
          const plat = s.link.platform === "hardware" ? "Real drone" : s.link.platform === "sitl" ? "Gazebo SITL" : "unidentified";
          A.setChip("tbLink", "s-ok", `Vehicle: ${plat}`, s.link.vehicle_id || "");
        } else {
          A.setChip("tbLink", "s-bad", "Vehicle not connected", "Start the mission executor next to Gazebo");
        }
        A.setChip("tbMission", A.stateClass(s.mission_state), `Mission: ${A.human(s.mission_state)}`);
        (listeners.__status || []).forEach(fn => fn(s));
      } catch {
        A.setChip("tbBackend", "s-bad", "Backend offline");
        A.setChip("tbLink", "s-off", "Vehicle: unknown");
        (listeners.__status || []).forEach(fn => fn(null));
      }
    },
    onStatus(fn) { A.on("__status", fn); if (A.status) fn(A.status); },
  };

  window.AERIS = A;
  document.addEventListener("DOMContentLoaded", () => {
    A.renderShell();
    const clock = () => { const el = document.getElementById("tbClock"); if (el) el.textContent = `${new Date().toISOString().slice(11, 19)} UTC`; };
    clock(); setInterval(clock, 1000);
    A.motion();
    A.connect();
    A.refreshStatus();
    setInterval(A.refreshStatus, 2000);
  });
}());
