import math
class WingKinematics:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dihedral = cfg.flap_dihedral_deg
        self.safe_min = cfg.wing_safe_min_deg
        self.safe_max = cfg.wing_safe_max_deg
    def angles(self, phase, amp_deg, roll_diff_deg=0.0):
        base = amp_deg * math.sin(phase) + self.dihedral
        left = base - roll_diff_deg
        right = base + roll_diff_deg
        return max(self.safe_min, min(self.safe_max, left)), max(self.safe_min, min(self.safe_max, right))
    def wing_to_servo(self, wing_deg):
        c = self.cfg
        f = (wing_deg - self.safe_min) / (self.safe_max - self.safe_min)
        return c.servo_offset_deg + max(0.0, min(1.0, f)) * c.servo_travel_deg
    def servo_to_wing(self, servo_deg):
        c = self.cfg
        f = (servo_deg - c.servo_offset_deg) / c.servo_travel_deg
        return self.safe_min + max(0.0, min(1.0, f)) * (self.safe_max - self.safe_min)
