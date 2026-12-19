# AERO-TWIN-AI

Universal turbofan engine digital twin, AI-based predictive maintenance and real-time performance monitoring.

> Note: this repository currently contains the **AERO-BUTTERFLY DT** flight-simulator code – a bionic flying-wing digital twin (ESP32-C3, ADXL345 accelerometer, MG90S servos) with a FastAPI backend and a browser-based 3D frontend – as the first digital-twin module of the platform.

## Features

- **Digital twin core** – aircraft model, aerodynamics, flight dynamics, environment and wing kinematics (`core/`)
- **Hardware twin** – telemetry, synchronization and hardware interface for the physical craft (`digital_twin/`, `sensors/`)
- **Simulation** – physics engine, trajectory generation and a real-time simulator loop (`simulation/`)
- **Controls** – flight controller and gamepad/joystick input (`controls/`)
- **Web dashboard** – FastAPI + WebSocket backend streaming state at ~30 FPS, with a 3D visualization frontend (`browser/`, `visualization/`)

## Requirements

- Python 3.10+
- See `requirements.txt`:

```sh
pip install -r requirements.txt
```

## Run

```sh
python main.py
```

The app starts at <http://127.0.0.1:8765> and opens in your browser automatically.

## Project structure

```
browser/
  backend/server.py        FastAPI + WebSocket server
  frontend/                HTML/CSS/JS 3D dashboard
controls/                  flight controller + joystick
core/                      aircraft model, aerodynamics, dynamics, config
digital_twin/              telemetry, synchronization, hardware interface
sensors/                   ADXL345 accelerometer, battery monitor
simulation/                physics engine, simulator, trajectory
visualization/             3D payloads (butterfly, environment)
main.py                    entry point
requirements.txt           dependencies
```

## License

MIT – see [LICENSE](LICENSE).
