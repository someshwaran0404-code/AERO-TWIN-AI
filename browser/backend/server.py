import asyncio, json, time
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from simulation.simulator import Simulator
from controls.joystick import JoystickState
from visualization.butterfly_3d import butterfly_payload
from visualization.environment_3d import environment_payload
ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "browser" / "frontend"
def create_app():
    sim = Simulator()
    app = FastAPI()
    app.extra_store = {'sim': sim} # Store for joystick bridge
    clients = set()
    @app.on_event("startup")
    async def _loop():
        async def run():
            last = time.perf_counter()
            while True:
                now = time.perf_counter()
                sim.advance(min(now - last, 0.1))
                last = now
                f = json.dumps(sim.last_frame)
                for c in list(clients):
                    try: await c.send_text(f)
                    except: clients.discard(c)
                await asyncio.sleep(0.03) # 30FPS UI
        asyncio.create_task(run())
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept(); clients.add(ws)
        try:
            while True:
                msg = await ws.receive_text()
                data = json.loads(msg)
                if data['type'] == 'input': sim.set_input(JoystickState.from_web(data['data']))
                if data['type'] == 'command': sim.command(data['cmd'], data.get('value'))
        except WebSocketDisconnect: pass
        finally: clients.discard(ws)
    @app.get("/api/scene")
    def api_scene(): return {"butterfly": butterfly_payload(sim.cfg), "environment": environment_payload()}
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="static")
    return app
