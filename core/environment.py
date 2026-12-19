import numpy as np
class EnvironmentConfig:
    wind_u: float = 0.0
    wind_v: float = -0.4
    gust_amp: float = 0.4
    turbulence: float = 0.2
class Environment:
    def __init__(self, cfg=None):
        self.cfg = cfg or EnvironmentConfig()
        self.t = 0.0
        self.rng = np.random.default_rng(7)
        self._ou = np.zeros(2)
    def wind(self, dt):
        self.t += dt
        self._ou += -1.5 * self._ou * dt + self.cfg.turbulence * np.sqrt(dt) * self.rng.standard_normal(2)
        g = self.cfg.gust_amp * np.array([np.sin(0.4 * self.t), np.cos(0.3 * self.t)])
        return np.array([self.cfg.wind_u, self.cfg.wind_v, 0.0]) + np.array([self._ou[0] + g[0], self._ou[1] + g[1], 0.0])
    def gust_strength(self):
        return float(np.linalg.norm(self._ou))
