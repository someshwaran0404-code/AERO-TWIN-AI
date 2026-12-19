import math
from dataclasses import dataclass
@dataclass
class FlightCommand:
    flap_hz: float = 0.0
    flap_amp_deg: float = 50.0
    roll_diff_deg: float = 0.0
    pitch_rad: float = 0.0
    roll_rad: float = 0.0
    turn_rate: float = 0.0
    e_stop: bool = False
class FlightController:
    def __init__(self, cfg, assist=False):
        self.cfg = cfg
        self.assist = assist
        self.flap_hz = 0.0
        self.events = []
        self._prev_btns = (False, False, False)
        self.offsets = (0.0, 0.0, 0.0, 0.0)
    def calibrate(self, js):
        self.offsets = (js.lx, js.ly, js.rx, js.ry)
    def update(self, js, dt, pitch, roll, yaw):
        lx = js.lx - self.offsets[0]
        ly = js.ly - self.offsets[1]
        rx = js.rx - self.offsets[2]
        ry = js.ry - self.offsets[3]
        target_hz = self.cfg.flapping_hz_min + (max(-1.0, min(1.0, ly)) + 1.0) * 0.5 * (self.cfg.flapping_hz_max - self.cfg.flapping_hz_min)
        self.flap_hz += max(-8.0 * dt, min(8.0 * dt, target_hz - self.flap_hz))
        cmd = FlightCommand()
        cmd.flap_hz = self.flap_hz
        cmd.flap_amp_deg = self.cfg.flap_amp_deg
        cmd.turn_rate = lx * 1.4
        cmd.pitch_rad = -ry * math.radians(18.0)
        cmd.roll_rad = rx * math.radians(22.0)
        if self.assist:
            cmd.pitch_rad -= 0.3 * pitch
            cmd.roll_rad -= 0.3 * roll
        cmd.roll_diff_deg = math.degrees(cmd.roll_rad) * 0.55
        btns = (bool(js.btn_start), bool(js.btn_reset), bool(js.btn_estop))
        for name, cur, prev in zip(("start", "reset", "estop"), btns, self._prev_btns):
            if cur and not prev:
                self.events.append(name)
        self._prev_btns = btns
        return cmd
