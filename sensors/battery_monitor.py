class BatteryModel:
    def __init__(self, cfg):
        self.cfg = cfg
        self.soc = 1.0
        self.v = 4.15
        self.i = 0.0
    def reset(self):
        self.soc = 1.0
        self.v = 4.15
        self.i = 0.0
    def step(self, f_hz, effort, dt):
        self.i = 0.18 + 0.42 * (f_hz / self.cfg.flapping_hz_max) ** 2 + 0.25 * effort
        voc = 3.35 + 0.85 * (self.soc ** 1.15)
        self.v = max(2.9, voc - self.i * self.cfg.battery_ri_ohm)
        self.soc = max(0.0, self.soc - self.i * dt / (self.cfg.battery_mah * 3.6))
