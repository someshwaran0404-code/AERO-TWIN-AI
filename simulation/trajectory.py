import collections
class TrajectoryRecorder:
    def __init__(self): self.pts = collections.deque(maxlen=2048)
    def record(self, x, y): self.pts.append((x, y))
    def clear(self): self.pts.clear()
