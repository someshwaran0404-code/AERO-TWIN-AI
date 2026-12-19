import math
from core.config import AircraftConfig
from simulation.physics_engine import PhysicsEngine
from controls.flight_controller import FlightController, FlightCommand
from controls.joystick import JoystickState
from digital_twin.hardware_interface import HardwareInterface
from digital_twin.synchronization import Synchronizer
from digital_twin.telemetry import build_frame
class Simulator:
    def __init__(self, cfg=None, mode="SIM"):
        self.cfg = cfg or AircraftConfig()
        self.mode = mode
        self.engine = PhysicsEngine(self.cfg)
        self.controller = FlightController(self.cfg, assist=(mode == "TRAINING"))
        self.twin = HardwareInterface(self.cfg, self.engine)
        self.sync = Synchronizer()
        self.input = JoystickState()
        self.armed = False
        self.estop = False
        self.state = "LANDED"
        self.sim_time = 0.0
        self._twin_frame = self.twin.frame()
        self.last_frame = build_frame(self)
    def set_input(self, js): self.input = js
    def command(self, name, arg=None):
        if name == "start":
            if not self.estop: self.armed = True
        elif name == "stop": self.armed = False
        elif name == "reset":
            self.estop = False
            self.armed = False
            self.engine.reset()
            self.sim_time = 0.0
            self.controller.flap_hz = 0.0
            self.state = "LANDED"
            self.twin.reset()
        elif name == "estop":
            self.estop = True
            self.armed = False
            self.state = "ESTOP"
        elif name == "mode" and arg in ("TRAINING", "SIM", "TWIN"):
            self.mode = arg
            self.controller.assist = (arg == "TRAINING")
        return {"mode": self.mode, "state": self.state, "armed": self.armed}
    def advance(self, dt_real):
        dt = min(max(dt_real, 0.0), 0.1)
        steps = max(1, int(round(dt / self.engine.dt)))
        h = dt / steps
        for _ in range(steps):
            p, r, y = (math.radians(v) for v in self.engine.last["euler_deg"])
            cmd = self.controller.update(self.input, h, p, r, y)
            for ev in self.controller.events: self.command(ev)
            self.controller.events.clear()
            if self.estop or (not self.armed and not self.engine.on_ground):
                cmd = FlightCommand(e_stop=True)
            self.engine.step(cmd)
            self.sim_time += h
        alt = self.engine.last["alt"]
        if self.estop: self.state = "ESTOP"
        elif not self.armed: self.state = "DESCENT" if alt > 0.3 else "LANDED"
        else: self.state = "FLIGHT" if alt > 0.3 else ("ARMED" if self.engine.on_ground else "DESCENT")
        if self.mode == "TWIN":
            self.twin.update(self.sim_time, dt)
            self._twin_frame = self.sync.update(self.last_frame, self.twin.frame())
        self.last_frame = build_frame(self)
