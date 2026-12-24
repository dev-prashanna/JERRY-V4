# JERRY V4

[![JERRY project video: Giving AI a Physical Interface](images/jerry-project-video-thumbnail.jpeg)](https://youtu.be/EUGx84GmfJs?si=eobNRmJOGNYHpYle)

JERRY is a phone-faced ESP32 rover controlled from a laptop dashboard. The phone streams camera video, plays speech, and renders an animated face. AURA on the laptop handles voice, perception, memory, and the Luna medium Codex agent. The ESP32 firmware owns the front IR obstacle stop and bounded motor leases.

![JERRY physical robot, front view](images/jerry-front.jpeg)

| Robot | Software |
|---|---|
| ![JERRY top view](images/jerry-top.jpeg) | ![JERRY dashboard](images/jerry-dashboard.png) |

## Repository layout

| Path | Purpose |
|---|---|
| `AURA/` | Laptop dashboard, duplex voice, camera/depth, Codex bridge, and scene memory |
| `AURA/aura_mcp/` | Tools exposed to Luna and the local dashboard bridge |
| `jerry_codex/`, `robot_http.py`, `robot_http_mcp.py` | Physical exploration and ESP32 HTTP control |
| `phone_camera/` | Laptop client for the Android camera, face, and audio endpoints |
| `android-phone-camera/` | Android phone app source, build script, and locally signed APK |
| `esp32-robot-safety/` | PlatformIO firmware for the physical rover |
| `docs/JERRY_AUTONOMOUS_EXPLORATION_ARCHITECTURE.md` | Exploration design and current implementation |

## Setup

This repository does not include API keys, Wi-Fi credentials, live camera links, model weights, or memory data.

1. Create a Python environment named `.venv-jerry` at the repository root (`python3 -m venv .venv-jerry`), then install desktop dependencies with `.venv-jerry/bin/pip install -r AURA/requirements-desktop.txt`. Install and sign in to the Codex CLI, and configure `run_aura_mcp.sh` as its `aura` MCP server.
2. Copy `AURA/.env.example` to `AURA/.env` and set any local credentials and device preferences there.
3. Copy `url.example.txt` to `url.txt` and replace its value with the private viewer link shown by the phone app. Copy `robot_url.example.txt` to `robot_url.txt` and set the ESP32 HTTP address.
4. Install `android-phone-camera/dist/jerry-phone-camera.apk` on the phone and tap **Start streaming**. The APK is signed with a local build key; keep the original signing key outside Git if you plan to install future updates over it.
5. Put the locally obtained Whisper, Kokoro, and Moondream model assets under `models/` as configured in `AURA/config/settings.py`.
6. Start the laptop dashboard with `./run_phone_jerry.sh`. The separate `./run_aura_mcp.sh` and `./run_robot_http_mcp.sh` scripts launch the Codex tool servers.

## Gazebo simulation

The Gazebo and ROS 2 simulation source is in `simulation/`. On Ubuntu with ROS 2 Jazzy and Gazebo Harmonic installed, build the model and launch the standalone simulator:

```bash
simulation/setup.sh
simulation/run_gazebo.sh
```

See [simulation setup and behavior](simulation/README.md) for the camera topics, world options, and the integrated dashboard requirements.

## ESP32 firmware

Copy `esp32-robot-safety/include/secrets.example.h` to `esp32-robot-safety/include/secrets.h` and set the robot's Wi-Fi credentials. Build and flash from `esp32-robot-safety/` with PlatformIO using `platformio.ini`. Keep `secrets.h` private.

## Exploration and memory

Luna medium reads fresh phone camera, relative depth, front IR state, and sensor measurements before choosing a short move. The host requests a 350 ms motion lease at PWM 200 and STOP after each pulse. The firmware front IR blocks forward obstacles; side and rear coverage is limited. The dashboard's STOP control remains available during exploration.

During an authorized roam session, AURA saves a separate scene photo at the start and approximately every minute. Scene records and timestamps live in the local SQLite memory database; images live under `~/.aura/memory/visual_assets/places_scenes/`. These runtime files are intentionally outside this repository. Physical exploration requires supervised validation on the actual robot.

![JERRY design](images/jerry-design.png)
