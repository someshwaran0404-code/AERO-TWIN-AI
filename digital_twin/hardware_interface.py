import json, time, math, numpy as np
from core.wing_kinematics import WingKinematics
class HardwareInterface:
    def __init__(self, cfg, engine):
        self.cfg = cfg
        self.engine = engine
        self.kin = WingKinematics(cfg)
        self.connected = False
        self.mode = "OFF"
        self.status = "DISABLED"
        self._last_rx = time.monotonic()
        self._phys = None
        self._rng = np.random.default_rng(42)
    def enable_mock(self):
        self.connected = True
        self.mode = "MOCK"
        self.status = "MOCK-ACTIVE"
        return True
    def disable(self):
        self.connected = False
        self.mode = "OFF"
        self.status = "DISABLED"
        self._phys = None
    def reset(self):
        self._phys = None
    def send_hold(self): pass
    def send_command_snapshot(self): pass
    def comm_ok(self): return self.connected
    def update(self, t, dt):
        if not self.connected or self.mode != "MOCK": return
        self._last_rx = time.monotonic()
        L = self.engine.last
        tl = self.kin.wing_to_servo(L["wing_l_deg"])
        tr = self.kin.wing_to_servo(L["wing_r_deg"])
        self._phys = {
            "pos": [L["pos"][0] + self._rng.normal(0, 0.01), L["pos"][1] + self._rng.normal(0, 0.01), L["alt"] + self._rng.normal(0, 0.005)],
            "euler": [L["euler_deg"][0] + self._rng.normal(0, 0.2), L["euler_deg"][1] + self._rng.normal(0, 0.2), L["euler_deg"][2]],
            "flap_phase_deg": (math.degrees(self.engine.flap_phase) - 4.0) % 360.0,
            "accel": [v + self._rng.normal(0, 0.05) for v in L["accel"]],
            "batt_v": round(self.engine.battery.v, 3),
            "servo_est": [round(tl + self._rng.normal(0, 0.4), 1), round(tr + self._rng.normal(0, 0.4), 1)],
            "servo_cmd": [round(tl, 1), round(tr, 1)]
        }
    def frame(self):
        return {"connected": self.connected, "mode": self.mode, "status": self.status,
                "physical": self._phys, "servo": self._phys.get("servo_cmd") if self._phys else None}
    def status_dict(self):
        return {"mode": self.mode, "status": self.status, "connected": self.connected, "ok": self.comm_ok()}
