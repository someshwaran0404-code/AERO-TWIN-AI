import math
def build_frame(sim):
    e = sim.engine
    L = e.last
    return {
        "t": round(sim.sim_time, 3), "mode": sim.mode, "state": sim.state,
        "pos": [round(v, 3) for v in (e.body.p[0], e.body.p[1], L["alt"])],
        "vel": [round(v, 2) for v in e.body.v],
        "speed": round(L["speed"], 2),
        "quat": [round(v, 4) for v in e.body.q],
        "euler": [round(v, 1) for v in L["euler_deg"]],
        "rates": [round(v, 1) for v in L["rates_deg"]],
        "flap": {"hz": round(e.last_hz, 2), "amp": sim.cfg.flap_amp_deg,
                 "phase_deg": round(math.degrees(e.flap_phase), 1),
                 "left_deg": round(L["wing_l_deg"], 1), "right_deg": round(L["wing_r_deg"], 1),
                 "servo_l": round(L["servo_l"], 1), "servo_r": round(L["servo_r"], 1)},
        "aero": {"lift": round(L["forces"][0], 4), "drag": round(L["forces"][1], 4),
                 "thrust": round(L["forces"][2], 4), "re": int(L["re"]),
                 "alpha_deg": round(L["alpha_deg"], 1), "wing_loading": round(sim.cfg.wing_loading(), 2)},
        "accel": [round(v, 2) for v in L["accel"]],
        "battery": {"v": round(e.battery.v, 3), "soc": round(e.battery.soc, 3)},
        "wind": {"u": round(L["wind"][0], 2), "v": round(L["wind"][1], 2),
                 "speed": round(math.hypot(L["wind"][0], L["wind"][1]), 2)},
        "safety": {"armed": sim.armed, "estop": sim.estop,
                   "comm_ok": sim.twin.comm_ok(), "hw": sim.twin.status},
        "input": {"lx": round(sim.input.lx, 2), "ly": round(sim.input.ly, 2),
                  "rx": round(sim.input.rx, 2), "ry": round(sim.input.ry, 2),
                  "btns": [sim.input.btn_start, sim.input.btn_reset, sim.input.btn_estop]},
        "twin": sim._twin_frame
    }
