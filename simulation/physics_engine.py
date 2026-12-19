import math, numpy as np
from core.config import AircraftConfig
from core.aerodynamics import AeroModel
from core.wing_kinematics import WingKinematics
from core.aircraft_model import AircraftModel
from core.environment import Environment
from core.flight_dynamics import RigidBody, quat_to_matrix, euler_from_matrix
from controls.flight_controller import FlightCommand
from sensors.adxl345 import SimADXL345
from sensors.battery_monitor import BatteryModel
class PhysicsEngine:
    def __init__(self, cfg=None, env=None, dt=0.002):
        self.cfg = cfg or AircraftConfig()
        self.env = env or Environment()
        self.aero = AeroModel(self.cfg, simplified=True)
        self.kin = WingKinematics(self.cfg)
        model = AircraftModel(self.cfg)
        self.body = RigidBody(model.mass, model.inertia)
        self.dt = dt
        self.ground_z = 0.02
        self.t = 0.0
        self.flap_phase = 0.0
        self.last_hz = 0.0
        self.euler = (0.0, 0.0, 0.0)
        self.on_ground = True
        self.adxl = SimADXL345()
        self.battery = BatteryModel(self.cfg)
        self.last = self._default_last()
    def _default_last(self):
        return {"speed": 0.0, "alt": 0.0, "pos": [0.0, 0.0, 0.02],
                "euler_deg": [0.0, 0.0, 0.0], "rates_deg": [0.0, 0.0, 0.0],
                "forces": [0.0, 0.0, 0.0], "re": 0, "alpha_deg": 0.0,
                "wing_l_deg": 0.0, "wing_r_deg": 0.0, "servo_l": 90.0, "servo_r": 90.0,
                "accel": [0.0, 0.0, 0.0], "wind": [0.0, 0.0], "gust": 0.0}
    def reset(self):
        self.body.reset()
        self.t = 0.0
        self.flap_phase = 0.0
        self.last_hz = 0.0
        self.euler = (0.0, 0.0, 0.0)
        self.on_ground = True
        self.adxl.reset()
        self.battery.reset()
        self.last = self._default_last()
    def step(self, cmd: FlightCommand):
        dt = self.dt
        b = self.body
        if cmd.e_stop:
            self.flap_phase = 0.0
            f_eff = 0.0
        else:
            f_eff = cmd.flap_hz
            self.flap_phase = (self.flap_phase + 2.0 * math.pi * f_eff * dt) % (2.0 * math.pi)
        left_deg, right_deg = self.kin.angles(self.flap_phase, cmd.flap_amp_deg, cmd.roll_diff_deg)
        R = quat_to_matrix(b.q)
        v_body = R.T @ b.v
        wind = self.env.wind(dt)
        u_vec = v_body - R.T @ wind
        u_rel = float(np.linalg.norm(u_vec))
        th, ph, ps = self.euler
        alpha = float(np.clip(math.radians(self.cfg.wing_incidence_deg) - th + math.atan2(u_vec[2], max(u_vec[0], 0.25)), -0.5, 0.5))
        lift, drag, thrust = self.aero.forces(u_rel, alpha, f_eff)
        Fb = np.zeros(3)
        Fb[2] += lift
        Fb[0] += thrust
        if u_rel > 1e-4:
            Fb -= (drag / u_rel) * u_vec
        tau = np.zeros(3)
        if not cmd.e_stop:
            tau[1] += 3e-3 * (cmd.pitch_rad - th) - 3e-4 * b.w[1]
            tau[0] -= 6e-3 * (cmd.roll_rad - ph) - 1.5e-3 * b.w[0]
            tau[2] -= 6e-4 * cmd.turn_rate - 6e-4 * b.w[2]
        tau[1] -= 9.8e-5 * math.sin(th)
        tau[0] += 6.1e-4 * math.sin(ph)
        tau -= b.w * 1.5e-5
        if cmd.e_stop:
            Fw = -10.0 * self.cfg.mass_kg * b.v
            tau = -b.w * 2e-3
        else:
            Fw = R @ Fb
            Fw[2] -= self.cfg.weight_n()
            if b.p[2] <= self.ground_z + 1e-4:
                hv = b.v.copy(); hv[2] = 0.0
                hn = float(np.linalg.norm(hv))
                if hn > 1e-3:
                    Fw[:2] -= 0.05 * self.cfg.weight_n() * hv / hn
        b.integrate(dt, Fw, tau)
        if b.p[2] < self.ground_z:
            b.p[2] = self.ground_z
            if b.v[2] < 0.0: b.v[2] = 0.0
        self.on_ground = b.p[2] <= self.ground_z + 1e-4
        if cmd.e_stop and self.on_ground:
            b.v = np.zeros(3); b.w = np.zeros(3)
            b.q = np.array([1.0, 0.0, 0.0, 0.0])
        self.euler = euler_from_matrix(quat_to_matrix(b.q))
        th2, ph2, ps2 = self.euler
        self.last = {
            "speed": float(np.linalg.norm(b.v)),
            "alt": float(b.p[2] - self.ground_z),
            "pos": [float(b.p[0]), float(b.p[1]), float(b.p[2])],
            "euler_deg": [math.degrees(th2), math.degrees(ph2), math.degrees(ps2)],
            "rates_deg": [math.degrees(b.w[1]), math.degrees(-b.w[0]), math.degrees(-b.w[2])],
            "forces": [lift, drag, thrust],
            "re": self.aero.reynolds(u_rel),
            "alpha_deg": math.degrees(alpha),
            "wing_l_deg": left_deg, "wing_r_deg": right_deg,
            "servo_l": self.kin.wing_to_servo(left_deg), "servo_r": self.kin.wing_to_servo(right_deg),
            "accel": [float(x) for x in Fb / self.cfg.mass_kg],
            "wind": [float(wind[0]), float(wind[1])],
            "gust": self.env.gust_strength()
        }
        self.last_hz = f_eff
        self.battery.step(f_eff, 0.3, dt)
        self.adxl.push(Fb / self.cfg.mass_kg, dt)
        self.t += dt
