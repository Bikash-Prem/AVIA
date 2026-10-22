# AERIS AI — running the mission-control website

The website is the operator's control station. You type a command (any task: "search the classroom
for students", "find the trees in the open ground", …), the ground LLM turns it into a mission, you
approve it, and the mission is sent to the vehicle. Today the vehicle is the team's mission executor
running next to **PX4 SITL + Gazebo on a separate Linux PC**; later it is the real drone. The website
contains no simulator.

## Start (this laptop)

```bash
ollama serve                      # Gemma 4 must be pulled: ollama pull gemma4:e4b
cd backend
python main.py                    # API + website on port 8000, listening on the network (HOST=0.0.0.0)
```

Open http://localhost:8000/dashboard.html. **System Configuration** shows the exact URL the Gazebo PC
must connect to (`ws://<this-laptop-ip>:8000/ws/drone?token=…`). Allow inbound TCP 8000 in the
Windows firewall for the private network.

## Connect the vehicle (Linux PC with Gazebo)

The team's executor implements `docs/drone-link-protocol.md`: connect, send `hello`, stream
`telemetry` / `map_update` / `detection` / `camera_frame` / `observation`, ACK missions, report
`mission_status`. Give the team `DRONE_LINK_TOKEN` and `MISSION_SIGNING_KEY` from `backend/.env`
over a private channel.

## Configuration (`backend/.env`, copy from `.env.example`)

| Key | Purpose |
|-----|---------|
| `HOST` | `0.0.0.0` so the Gazebo PC can connect. Anyone on the network can read status; actions need the operator token. Use a trusted network. |
| `OPERATOR_TOKEN` | Sign-in token for privileged actions (approve, cancel, flight requests, detection verification) |
| `MISSION_SIGNING_KEY`, `DRONE_LINK_TOKEN` | Shared with the vehicle executor; never commit or paste in chat |
| `OLLAMA_MODEL`, `OLLAMA_TIMEOUT` | Ground LLM. On this CPU-only laptop a mission plan takes 1–3 minutes |
| `MISSION_*`, `OUTDOOR_*` | Indoor and outdoor altitude / geofence limits |
| `ALLOW_DIRECT_CONTROL` | Keep `false`: direct velocity/MAVSDK commands bypass the vehicle's safety supervisor |

## Pages

Mission Control (`dashboard.html`) · Flight · Camera & VLM · Map · Detections · Mission & Skills ·
Flight Logs · System Configuration. Every page shows only what the connected vehicle sends, labelled
**Gazebo SITL** or **Live drone**.

Styling: Tailwind (`npm install`, then `npm run css` rebuilds `styles/tailwind.css`), GSAP and Three.js are vendored in `vendor/`. The landing page is `index.html` + `scripts/landing.js`.

Page bodies live in `tools/pages/*.html`; regenerate with `python tools/build_pages.py`. Page logic is
in `scripts/pages/*.js`, shared code in `scripts/aeris-*.js`, theme in `styles/aeris.css`.

## Tests

```bash
cd backend && python -m pytest tests -q
```

The previous website is kept in `legacy/`.
