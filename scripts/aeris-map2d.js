/* 2D map renderer for the vehicle's map frame (x forward = screen up, y left = screen left).
   Draws the occupancy grid, trail, planned path, frontiers, detections and the vehicle pose
   exactly as received over the link (docs/drone-link-protocol.md §4.2). */
(function () {
  const C = { free: [10, 30, 46], occupied: [38, 128, 158], unknown: [3, 7, 13], trail: "#00d5ff",
    planned: "#2ef29a", frontier: "#a78bfa", drone: "#00d5ff", home: "#2ef29a", grid: "rgba(0,213,255,0.07)" };
  const DET = { verified: "#2ef29a", rejected: "#5c7189", unverified: "#ffb020" };

  function decodeGrid(g) {
    const raw = atob(g.data);
    const cells = new Int8Array(raw.length);
    for (let i = 0; i < raw.length; i++) cells[i] = raw.charCodeAt(i) << 24 >> 24;
    return cells;
  }

  class Map2D {
    constructor(canvas, opts = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.layers = Object.assign({ grid: true, trail: true, planned: true, frontiers: true, detections: true,
        uncertainty: true, labels: true }, opts.layers || {});
      this.data = null;
      this.extra = {};
      this.onClick = opts.onClick || null;
      this._gridKey = null;
      this._gridCanvas = document.createElement("canvas");
      new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
      canvas.addEventListener("click", e => this._click(e));
      this.resize();
    }
    resize() {
      const r = this.canvas.parentElement.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      this.canvas.width = Math.max(10, r.width * dpr);
      this.canvas.height = Math.max(10, r.height * dpr);
      this.canvas.style.width = r.width + "px";
      this.canvas.style.height = r.height + "px";
      this.draw();
    }
    /** data = {map, trail, telemetry, detections} as returned by /api/map/current */
    set(data, extra = {}) { this.data = data; this.extra = extra; this.draw(); }
    toggle(layer, on) { this.layers[layer] = on; this.draw(); }

    _bounds() {
      const d = this.data, xs = [0], ys = [0];
      const g = d.map?.grid;
      if (g) {
        xs.push(g.origin.x, g.origin.x + g.width * g.resolution_m);
        ys.push(g.origin.y, g.origin.y + g.height * g.resolution_m);
      }
      (d.trail || []).forEach(([x, y]) => { xs.push(x); ys.push(y); });
      (d.detections || []).forEach(det => { if (det.position?.x != null) { xs.push(det.position.x); ys.push(det.position.y); } });
      const p = d.telemetry?.pose;
      if (p) { xs.push(p.x); ys.push(p.y); }
      let [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      const span = Math.max(x1 - x0, y1 - y0, 8);  // never zoom in tighter than 8 m
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      return { x0: cx - span / 2 - 1, x1: cx + span / 2 + 1, y0: cy - span / 2 - 1, y1: cy + span / 2 + 1 };
    }
    _fit() {
      const b = this._bounds(), W = this.canvas.width, H = this.canvas.height;
      const s = Math.min(W / (b.y1 - b.y0), H / (b.x1 - b.x0));
      const cu = W / 2, cv = H / 2, mx = (b.x0 + b.x1) / 2, my = (b.y0 + b.y1) / 2;
      this.s = s;
      this.P = (x, y) => [cu - (y - my) * s, cv - (x - mx) * s];
      this.inv = (u, v) => [mx - (v - cv) / s, my - (u - cu) / s];
    }
    _click(e) {
      if (!this.onClick || !this.data) return;
      const r = this.canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      const [x, y] = this.inv((e.clientX - r.left) * dpr, (e.clientY - r.top) * dpr);
      this.onClick({ x, y });
    }
    _gridImage(g) {
      const key = `${g.width}x${g.height}:${g.data.length}:${g.data.slice(0, 64)}:${g.data.slice(-64)}`;
      if (key === this._gridKey) return this._gridCanvas;
      const cells = decodeGrid(g);
      // Image is rotated so image-x follows -y (screen right) and image-y follows -x (screen down).
      const gc = this._gridCanvas;
      gc.width = g.height; gc.height = g.width;
      const ctx = gc.getContext("2d"), img = ctx.createImageData(gc.width, gc.height);
      for (let cy = 0; cy < g.height; cy++) {
        for (let cx = 0; cx < g.width; cx++) {
          const v = cells[cx + cy * g.width];
          const col = v < 0 ? C.unknown : v >= 50 ? C.occupied : C.free;
          const px = g.height - 1 - cy, py = g.width - 1 - cx, o = (py * gc.width + px) * 4;
          img.data[o] = col[0]; img.data[o + 1] = col[1]; img.data[o + 2] = col[2]; img.data[o + 3] = 255;
        }
      }
      ctx.putImageData(img, 0, 0);
      this._gridKey = key;
      return gc;
    }
    draw() {
      const ctx = this.ctx, d = this.data, L = this.layers, dpr = window.devicePixelRatio || 1;
      ctx.fillStyle = "#03070d";
      ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
      if (!d) return;
      this._fit();
      const P = this.P, s = this.s;
      // 1 m reference grid
      const b = this._bounds();
      ctx.strokeStyle = C.grid; ctx.lineWidth = 1;
      for (let x = Math.ceil(b.x0); x <= b.x1; x++) { const [u0, v] = P(x, b.y1), [u1] = P(x, b.y0); ctx.beginPath(); ctx.moveTo(u0, v); ctx.lineTo(u1, v); ctx.stroke(); }
      for (let y = Math.ceil(b.y0); y <= b.y1; y++) { const [u, v0] = P(b.x1, y), [, v1] = P(b.x0, y); ctx.beginPath(); ctx.moveTo(u, v0); ctx.lineTo(u, v1); ctx.stroke(); }
      const g = d.map?.grid;
      if (L.grid && g) {
        const [u, v] = P(g.origin.x + g.width * g.resolution_m, g.origin.y + g.height * g.resolution_m);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(this._gridImage(g), u, v, g.height * g.resolution_m * s, g.width * g.resolution_m * s);
      }
      const line = (pts, color, width, dash) => {
        if (!pts || pts.length < 2) return;
        ctx.strokeStyle = color; ctx.lineWidth = width * dpr; ctx.setLineDash(dash ? dash.map(v => v * dpr) : []);
        ctx.beginPath();
        pts.forEach(([x, y], i) => { const [u, v] = P(x, y); i ? ctx.lineTo(u, v) : ctx.moveTo(u, v); });
        ctx.stroke(); ctx.setLineDash([]);
      };
      const dot = (x, y, r, fill, stroke) => {
        const [u, v] = P(x, y);
        ctx.beginPath(); ctx.arc(u, v, r * dpr, 0, Math.PI * 2);
        ctx.fillStyle = fill; ctx.fill();
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 2 * dpr; ctx.stroke(); }
      };
      if (L.frontiers) (d.map?.frontiers || []).forEach(([x, y]) => dot(x, y, 3, C.frontier));
      if (L.trail) line(d.trail, "rgba(0,213,255,0.6)", 2);
      if (L.planned) line(d.map?.path, C.planned, 2.5, [7, 5]);
      dot(0, 0, 6, C.home);  // takeoff point = map origin
      if (L.detections) (d.detections || []).forEach(det => {
        if (det.position?.x == null) return;
        if (det.position_sigma_m && L.uncertainty) {
          const [u, v] = P(det.position.x, det.position.y);
          ctx.beginPath(); ctx.arc(u, v, det.position_sigma_m * s, 0, Math.PI * 2);
          ctx.fillStyle = "rgba(255,93,108,0.12)"; ctx.fill();
        }
        dot(det.position.x, det.position.y, 6, DET[det.verification] || DET.unverified, "#05090f");
        if (this.extra.selected === det.id) dot(det.position.x, det.position.y, 11, "transparent", "#ffffff");
        if (L.labels) {
          const [u, v] = P(det.position.x, det.position.y);
          ctx.fillStyle = "#e3ecf7"; ctx.font = `${11 * dpr}px Inter, sans-serif`; ctx.textAlign = "left";
          ctx.fillText(det.target, u + 9 * dpr, v - 6 * dpr);
        }
      });
      const p = d.telemetry?.pose;
      if (p) {
        const [u, v] = P(p.x, p.y), sigma = d.telemetry.localization?.sigma_m;
        if (L.uncertainty && sigma) {
          ctx.beginPath(); ctx.arc(u, v, Math.max(4 * dpr, sigma * 2 * s), 0, Math.PI * 2);
          ctx.fillStyle = sigma > 0.3 ? "rgba(255,181,71,0.18)" : "rgba(0,213,255,0.15)"; ctx.fill();
        }
        ctx.save(); ctx.translate(u, v); ctx.rotate(-(p.yaw || 0));
        ctx.beginPath(); ctx.moveTo(0, -11 * dpr); ctx.lineTo(7 * dpr, 7 * dpr); ctx.lineTo(0, 3 * dpr); ctx.lineTo(-7 * dpr, 7 * dpr); ctx.closePath();
        ctx.fillStyle = C.drone; ctx.shadowColor = C.drone; ctx.shadowBlur = 10 * dpr; ctx.fill();
        ctx.restore();
      }
    }
  }

  window.AERISMap2D = Map2D;
}());
