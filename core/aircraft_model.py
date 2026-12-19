class AircraftModel:
    def __init__(self, cfg):
        self.cfg = cfg
    @property
    def mass(self): return self.cfg.mass_kg
    @property
    def weight(self): return self.cfg.weight_n()
    @property
    def inertia(self): return (self.cfg.inertia_ix, self.cfg.inertia_iy, self.cfg.inertia_iz)
