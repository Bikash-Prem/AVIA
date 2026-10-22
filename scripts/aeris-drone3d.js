/* Three.js quadrotor rendered as a cyan hologram; shared by the console widget and the landing page. */
import * as THREE from "../vendor/three/three.module.min.js";

const CYAN = 0x00d5ff, AMBER = 0xffb020;

function holo(geo, opacity = 0.16) {
  const g = new THREE.Group();
  g.add(new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity, depthWrite: false, blending: THREE.AdditiveBlending })));
  g.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo, 20), new THREE.LineBasicMaterial({ color: CYAN, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending })));
  return g;
}

export function buildDrone() {
  const g = new THREE.Group();
  g.add(holo(new THREE.BoxGeometry(0.34, 0.09, 0.46), 0.14));
  const top = holo(new THREE.CylinderGeometry(0.1, 0.13, 0.06, 6), 0.22);
  top.position.set(0, 0.07, -0.02);
  g.add(top);
  const cam = holo(new THREE.SphereGeometry(0.06, 10, 8), 0.3);
  cam.position.set(0, -0.06, -0.24);
  g.add(cam);
  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.04, 0.12, 4), new THREE.MeshBasicMaterial({ color: AMBER }));
  nose.rotation.x = -Math.PI / 2;
  nose.position.set(0, 0.01, -0.31);
  g.add(nose);
  const rotors = [];
  for (const [dx, dz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) {
    const arm = holo(new THREE.BoxGeometry(0.03, 0.025, 0.42), 0.2);
    arm.position.set(dx * 0.15, 0, dz * 0.15);
    arm.rotation.y = Math.atan2(dx, dz);
    g.add(arm);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.006, 6, 48), new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending }));
    ring.rotation.x = Math.PI / 2;
    ring.position.set(dx * 0.3, 0.04, dz * 0.3);
    g.add(ring);
    const disc = new THREE.Mesh(new THREE.CircleGeometry(0.145, 40), new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.08, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
    disc.rotation.x = -Math.PI / 2;
    disc.position.copy(ring.position);
    g.add(disc);
    const blade = new THREE.Mesh(new THREE.BoxGeometry(0.27, 0.004, 0.018), new THREE.MeshBasicMaterial({ color: 0xbff4ff, transparent: true, opacity: 0.9 }));
    blade.position.copy(ring.position);
    g.add(blade);
    rotors.push(blade);
  }
  g.userData.rotors = rotors;
  return g;
}

/** Console widget: hologram turns with the vehicle heading; rotors spin while airborne; radar sweep below. */
export function createDroneWidget(container, readout) {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  container.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 50);

  const grid = new THREE.PolarGridHelper(1.4, 12, 4, 64, 0x0b4a5c, 0x0b3442);
  grid.position.y = -0.5;
  scene.add(grid);
  const sweep = new THREE.Mesh(new THREE.CircleGeometry(1.4, 48, 0, Math.PI / 5), new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.12, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
  sweep.rotation.x = -Math.PI / 2;
  sweep.position.y = -0.495;
  scene.add(sweep);
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.004, 0.5, 6), new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, opacity: 0.5 }));
  scene.add(beam);

  const drone = buildDrone();
  scene.add(drone);

  const state = { yaw: 0, targetYaw: 0, spin: 0.15, targetSpin: 0.15, alt: 0, targetAlt: 0 };
  const resize = () => {
    const r = container.getBoundingClientRect();
    const w = Math.max(10, r.width), h = Math.max(10, r.height);
    renderer.setSize(w, h, false);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(container);
  resize();

  const clock = new THREE.Clock();
  const tick = () => {
    requestAnimationFrame(tick);
    if (document.hidden) return;
    const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;
    state.yaw += (state.targetYaw - state.yaw) * Math.min(1, dt * 5);
    state.spin += (state.targetSpin - state.spin) * Math.min(1, dt * 3);
    state.alt += (state.targetAlt - state.alt) * Math.min(1, dt * 3);
    drone.rotation.y = -state.yaw + Math.PI;
    drone.position.y = state.alt * 0.12 + (calm ? 0 : Math.sin(t * 1.6) * 0.03);
    beam.position.y = (drone.position.y - 0.5) / 2;
    beam.scale.y = Math.max(0.01, (drone.position.y + 0.5) / 0.5);
    for (const r of drone.userData.rotors) r.rotation.y += state.spin * dt * 60;
    if (!calm) sweep.rotation.z -= dt * 1.4;
    camera.position.set(Math.sin(t * 0.2) * (calm ? 0 : 0.3) + 1.55, 0.95, 1.75);
    camera.lookAt(0, -0.05, 0);
    renderer.render(scene, camera);
  };
  tick();

  return {
    update(t) {
      if (t) {
        state.targetYaw = t.pose.yaw || 0;
        state.targetAlt = Math.min(t.pose.z || 0, 10);
        state.targetSpin = t.in_air === false ? 0.04 : 0.9;
      } else {
        state.targetSpin = 0.1;
        state.targetAlt = 0;
      }
      if (readout) {
        readout.textContent = t
          ? `HDG ${String(Math.round(((t.pose.yaw * 180) / Math.PI + 360) % 360)).padStart(3, "0")}°  ALT ${t.pose.z.toFixed(1)} M`
          : "NO TELEMETRY";
      }
    },
  };
}
