import socket, threading, webbrowser, uvicorn, asyncio, pygame, json
from browser.backend.server import create_app
# --- JOYSTICK BRIDGE ---
# This part reads your Magic Gamepad from Windows and sends it to the Simulator
class JoystickBridge:
    def __init__(self, sim):
        self.sim = sim
        pygame.init()
        pygame.joystick.init()
        self.joy = None
        self.running = True
    def update(self):
        if pygame.joystick.get_count() > 0 and self.joy is None:
            self.joy = pygame.joystick.Joystick(0)
            self.joy.init()
            print(f"Magic Gamepad Connected: {self.joy.get_name()}")
        if self.joy:
            pygame.event.pump()
            # Mapping Magic Gamepad axes to Butterfly
            # ly: Flap, lx: Yaw, ry: Pitch, rx: Roll
            data = {
                "lx": self.joy.get_axis(0),
                "ly": -self.joy.get_axis(1), # Inverted for throttle
                "rx": self.joy.get_axis(2) if self.joy.get_numaxes() > 2 else 0,
                "ry": -self.joy.get_axis(3) if self.joy.get_numaxes() > 3 else 0,
                "btn_start": self.joy.get_button(0),
                "btn_reset": self.joy.get_button(1)
            }
            from controls.joystick import JoystickState
            self.sim.set_input(JoystickState.from_web(data))
            if data["btn_start"]: self.sim.command("start")
            if data["btn_reset"]: self.sim.command("reset")
def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(('8.8.8.8', 80)); ip = s.getsockname()[0]
    except: ip = '127.0.0.1'
    finally: s.close()
    return ip
def main():
    ip = get_ip()
    port = 8765
    server_app = create_app()
    # Start the joystick bridge in a background thread
    # Note: sim is created inside create_app, we access it via the app state
    bridge = JoystickBridge(server_app.extra_store['sim'])
    def bridge_loop():
        while True:
            bridge.update()
            pygame.time.wait(20) # 50Hz updates
    t = threading.Thread(target=bridge_loop, daemon=True)
    t.start()
    print(f"\n" + "="*50)
    print(f"HOST ACTIVE")
    print(f"Magic Gamepad: Waiting for connection...")
    print(f"Web Dashboard: http://localhost:{port}")
    print(f"="*50 + "\n")
    threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    uvicorn.run(server_app, host="0.0.0.0", port=port, log_level="error")
if __name__ == "__main__":
    main()
