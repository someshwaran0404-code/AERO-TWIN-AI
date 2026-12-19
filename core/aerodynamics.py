import math
import numpy as np
RHO = 1.225
NU = 1.81e-5
class AeroModel:
    def __init__(self, cfg, simplified=True):
        self.cfg = cfg
        self.simplified = simplified
        self.S = cfg.wing_area()
        self.b = cfg.wing_chord_m * 0.5
        self.AR = cfg.wingspan_m ** 2 / self.S
        self.e = 0.6
        self.CL_slope = 6.0
        self.CD0 = 0.06
        self.CT = 0.28
        self.k_flap_lift = 0.35
        self.U_hover = 2.0
        self.hover_floor = 0.32
        self.CL_max = 2.4
    def reynolds(self, u_rel):
        return max(u_rel, 1e-3) * self.cfg.wing_chord_m / NU
    def cl(self, alpha_rad, re):
        corr = 1.0 if self.simplified else (0.55 + 0.45 * min(re / 30000.0, 1.0))
        return float(np.clip(self.CL_slope * math.sin(alpha_rad) * corr, -1.8, self.CL_max))
    def forces(self, u_rel, alpha_rad, f_hz):
        re = self.reynolds(u_rel)
        cl = self.cl(alpha_rad, re)
        uf = 2.0 * math.pi * self.b * f_hz
        u2 = u_rel * u_rel + self.k_flap_lift * uf * uf
        hover = self.hover_floor + (1.0 - self.hover_floor) * (u_rel * u_rel) / (self.U_hover ** 2 + u_rel * u_rel)
        lift = 0.5 * RHO * u2 * self.S * cl * hover
        cd = self.CD0 + cl * cl / (math.pi * self.AR * self.e)
        drag = 0.5 * RHO * u_rel * u_rel * self.S * cd + 1.5e-4 * f_hz * f_hz
        ff = 0.6 + 0.4 * min(f_hz / 10.0, 1.0)
        thrust = 0.5 * RHO * self.S * uf * uf * self.CT * ff
        return lift, drag, thrust
    def max_lift_at_rest(self):
        uf = 2.0 * math.pi * self.b * self.cfg.flapping_hz_max
        u2 = self.k_flap_lift * uf * uf
        cl = self.cl(math.radians(12.0), 1e3)
        return 0.5 * RHO * u2 * self.S * cl * self.hover_floor
    def hover_capability(self):
        w = self.cfg.weight_n()
        l0 = self.max_lift_at_rest()
        return {"max_lift_at_rest_n": round(l0, 4), "weight_n": round(w, 4), "can_hover": l0 > w}
