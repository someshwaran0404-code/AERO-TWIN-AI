from collections import deque
import numpy as np
class SimADXL345:
    def __init__(self):
        self.buf = deque(maxlen=200)
        self.latest = [0.0, 0.0, 0.0]
    def push(self, accel_body, dt):
        s = [float(v) for v in np.clip(accel_body, -30.0, 30.0)]
        self.latest = s
        self.buf.append(s)
    def reset(self):
        self.buf.clear()
        self.latest = [0.0, 0.0, 0.0]
