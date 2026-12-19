from dataclasses import dataclass
@dataclass
class JoystickState:
    lx: float = 0.0
    ly: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    btn_start: bool = False
    btn_reset: bool = False
    btn_estop: bool = False
    source: str = "none"
    @classmethod
    def from_web(cls, d):
        def f(k):
            try: return max(-1.0, min(1.0, float(d.get(k, 0.0))))
            except: return 0.0
        return cls(lx=f("lx"), ly=f("ly"), rx=f("rx"), ry=f("ry"),
                   btn_start=bool(d.get("btn_start")),
                   btn_reset=bool(d.get("btn_reset")),
                   btn_estop=bool(d.get("btn_estop")), source="web")
